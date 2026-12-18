# -*- coding: utf-8 -*-
"""Contract and consistency check for the PINS Mobile client (C# edition or Java edition: the flavour is detected from src/).

WHAT RUNS: a real PINS backend is started in-process on 127.0.0.1 (ephemeral port, throw-away demo database) and a scripted scenario
replays, over HTTP, the exact requests the client source builds (route, argument names, JSON types). The client source is then parsed
(text analysis only - the client code itself is NOT executed) and compared with what the backend did.

WHAT IT PROVES: every route the client calls exists; argument names match the backend signatures and every required argument is sent;
argument JSON types match what the backend accepted; every response field the client reads exists in a live reply; the client's rating
constants, tier tables, claim status machine, field limits and permission gates equal the backend's; outbox payload keys written by the
UI side are the keys the sync side reads; the sources respect the era profile; (Java) every cross-class call resolves with the right arity.

WHAT IT DOES NOT PROVE: that the client compiles or behaves correctly on Windows Mobile / BlackBerry, that its JSON, money and date code
produce the text the scenario assumes, or anything about the UI. See docs/modernization/STATIC_VALIDATION.md.

Usage:  python -W ignore -I tools/qa/contract-check.py            run every check
        python -W ignore -I tools/qa/contract-check.py --mutate   also prove the checker catches 12 kinds of deliberate breakage
"""
from __future__ import print_function
import contextlib
import datetime
import inspect
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import uuid

sys.dont_write_bytecode = True
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tests', 'py'))
sys.path.insert(0, os.path.join(ROOT, 'backend'))

CS_DIR = os.path.join('src', 'PinsMobile')
JAVA_DIR = os.path.join('src', 'com', 'pins', 'mobile')


def flavour(root):
    return 'csharp' if os.path.isdir(os.path.join(root, CS_DIR)) else 'java'


# ============================================================================================ text helpers
def mask(text):
    """Same-length copy with comments removed and the CONTENT of string/char literals blanked (quotes kept), so structure can be parsed safely."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            while i < n and text[i] != '\n':
                out[i] = ' '
                i += 1
        elif c == '/' and i + 1 < n and text[i + 1] == '*':
            while i < n and not (text[i] == '*' and i + 1 < n and text[i + 1] == '/'):
                if text[i] != '\n':
                    out[i] = ' '
                i += 1
            for j in (i, i + 1):
                if j < n:
                    out[j] = ' '
            i += 2
        elif c in '"\'':
            q = c
            i += 1
            while i < n and text[i] != q:
                if text[i] == '\\' and i + 1 < n:
                    out[i] = ' '
                    i += 1
                if text[i] != '\n':
                    out[i] = ' '
                i += 1
            i += 1
        else:
            i += 1
    return ''.join(out)


def match(masked, open_at):
    """Index of the bracket that closes the one at open_at (masked text), or -1."""
    pairs = {'(': ')', '{': '}', '[': ']'}
    stack = []
    for i in range(open_at, len(masked)):
        ch = masked[i]
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in ')}]':
            if not stack or stack.pop() != ch:
                return -1
            if not stack:
                return i
    return -1


def split_top(masked, orig, start, end):
    """Split orig[start:end] at top-level commas (decided on the masked text)."""
    parts, depth, last = [], 0, start
    for i in range(start, end):
        ch = masked[i]
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == ',' and depth == 0:
            parts.append(orig[last:i].strip())
            last = i + 1
    tail = orig[last:end].strip()
    if tail or parts:
        parts.append(tail)
    return parts


def lit(s):
    m = re.match(r'^"((?:[^"\\]|\\.)*)"$', s.strip())
    return m.group(1) if m else None


class Method(object):
    def __init__(self, name, rtype, params, body, body_orig, start):
        self.name, self.rtype, self.params, self.body, self.body_orig, self.start = name, rtype, params, body, body_orig, start


def methods(orig, fl):
    m = mask(orig)
    if fl == 'csharp':
        head = re.compile(r'(?:public|private|internal)\s+(?:static\s+)?([\w\[\]]+)\s+(\w+)\s*\(([^)]*)\)\s*\{')
    else:
        head = re.compile(r'(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?(?:synchronized\s+)?([\w\[\].]+)\s+(\w+)\s*\(([^)]*)\)\s*(?:throws\s+[\w., ]+)?\s*\{')
    found = []
    for h in head.finditer(m):
        brace = h.end() - 1
        close = match(m, brace)
        if close < 0:
            continue
        params = []
        for p in [x.strip() for x in orig[h.start(3):h.end(3)].split(',') if x.strip()]:
            toks = p.replace('final ', '').split()
            params.append((toks[-2], toks[-1]))
        found.append(Method(h.group(2), h.group(1), params, m[brace:close + 1], orig[brace:close + 1], h.start()))
    return found


def read(path):
    with io.open(path, 'r', encoding='utf-8') as f:
        return f.read()


def client_files(root):
    fl = flavour(root)
    d = os.path.join(root, CS_DIR if fl == 'csharp' else JAVA_DIR)
    ext = '.cs' if fl == 'csharp' else '.java'
    return dict((n, os.path.join(d, n)) for n in sorted(os.listdir(d)) if n.endswith(ext))


# ============================================================================================ live scenario
def jtype(v):
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'boolean'
    if isinstance(v, int):
        return 'number'
    return 'string'


def collect_keys(v, out):
    if isinstance(v, dict):
        for k, x in v.items():
            out.add(k)
            collect_keys(x, out)
    elif isinstance(v, list):
        for x in v:
            collect_keys(x, out)


class Wire(object):
    def __init__(self, port):
        self.base = 'http://127.0.0.1:%d' % port

    def post(self, path, obj, token=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(obj).encode('utf-8'), headers={'Content-Type': 'application/json'})
        if token:
            req.add_header('X-Pins-Token', token)
        try:
            r = urllib.request.urlopen(req, timeout=30)
            status, body = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read()
        return status, json.loads(body.decode('utf-8'))


GATES = {
    'CUSTOMER_READ': ['customers/search', 'policies/search'],
    'CUSTOMER_WRITE': ['customers/create', 'customers/update', 'customers/add_property'],
    'POLICY_QUOTE': ['policies/quote'],
    'POLICY_BIND': ['policies/bind', 'policies/activate'],
    'CLAIM_WRITE': ['claims/search', 'claims/fnol'],
    'CLAIM_PAY': ['claims/pay'],
}


def run_live():
    import support
    from pins import dbtool
    from pins import server as pins_server
    live = {'calls': {}, 'sigs': {}, 'routes': [], 'problems': [], 'login_keys': None, 'gate_checked': 0}
    with contextlib.redirect_stdout(io.StringIO()):
        env = support.Env(customers=15)
    app = env.app
    live['routes'] = sorted(app.routes())
    for g, svc in app.groups.items():
        for name in dir(svc):
            r = '%s/%s' % (g, name)
            if r in live['routes']:
                ps = inspect.signature(getattr(svc, name)).parameters
                live['sigs'][r] = {'params': [p for p in ps if p != 'token'], 'required': [p for p, v in ps.items() if p != 'token' and v.default is inspect._empty]}
    pins_server.Handler.log_message = lambda self, fmt, *args: None      # keep the report readable; the checker prints its own results
    srv = pins_server.make_server(app, 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever)
    t.daemon = True
    t.start()
    w = Wire(port)
    try:
        def login(user):
            st, body = w.post('/api/login', dict([('username', user), ('password', support.PASSWORD)]))
            assert st == 200 and body['ok'], 'login as %s failed: %s' % (user, body)
            k = set()
            collect_keys(body['data'], k)
            live['login_keys'] = k
            return body['data']['token']

        def call(route, token, **kw):
            st, body = w.post('/api/' + route, kw, token)
            rec = live['calls'].setdefault(route, {'args': list(kw.keys()), 'types': dict((a, jtype(v)) for a, v in kw.items()), 'keys': set(), 'kind': None})
            if st != 200 or not body.get('ok'):
                live['problems'].append('scenario step %s was refused by the backend (HTTP %s): %s' % (route, st, body.get('message')))
                return None
            d = body['data']
            collect_keys(d, rec['keys'])
            rec['kind'] = 'int' if (isinstance(d, int) and not isinstance(d, bool)) else 'null' if d is None else 'array' if isinstance(d, list) else 'object'
            return d

        admin = login('demo05')
        call('auth/whoami', admin)
        today = datetime.date.today()
        cid = call('customers/create', admin, name='Contract ' + uuid.uuid4().hex[:8], email='c@example.invalid', phone='555-0100', dob='1980-01-01')
        call('customers/update', admin, customer_id=cid, email='d@example.invalid', phone='555-0101')
        pid = call('customers/add_property', admin, customer_id=cid, address='9 Wire Road', city='Riverton', region='N1', year_built=1995,
                   construction='BRICK', replacement_value='300000.00', flood_zone=False)
        pol = call('policies/quote', admin, property_id=pid, sum_insured='250000.00', deductible='2500.00', effective=(today - datetime.timedelta(days=30)).isoformat())
        call('policies/bind', admin, policy_id=pol)
        call('policies/activate', admin, policy_id=pol)
        call('customers/search', admin, text='Contract')
        call('customers/get', admin, customer_id=cid)
        call('policies/search', admin, status=None, text=None)
        call('policies/get', admin, policy_id=pol)
        c1 = call('claims/fnol', admin, policy_id=pol, loss_date=(today - datetime.timedelta(days=5)).isoformat(), description='Water damage in the kitchen')
        call('claims/set_reserve', admin, claim_id=c1, reserve='1000.00')
        call('claims/flag_fraud', admin, claim_id=c1, flag=True)
        call('claims/pay', admin, claim_id=c1, amount='500.00')
        call('claims/settle', admin, claim_id=c1)
        call('claims/close', admin, claim_id=c1)
        c2 = call('claims/fnol', admin, policy_id=pol, loss_date=(today - datetime.timedelta(days=4)).isoformat(), description='Second loss')
        call('claims/deny', admin, claim_id=c2)
        call('claims/get', admin, claim_id=c1)
        call('claims/search', admin, status=None, fraud_only=False)
        # permission gates: a role without the permission must get 403, a role with it must not
        roles = dict((user, role) for user, role in dbtool.USERS)
        by_role = {}
        for user, role in dbtool.USERS:
            by_role.setdefault(role, user)
        dummy = {
            'customers/search': dict(text=None), 'policies/search': dict(status=None, text=None),
            'customers/create': dict(name='Gate ' + uuid.uuid4().hex[:8], email=None, phone=None, dob='1980-01-01'),
            'customers/update': dict(customer_id=999999999, email=None, phone=None),
            'customers/add_property': dict(customer_id=999999999, address='x', city='y', region='N1', year_built=1990, construction='BRICK', replacement_value='1000.00', flood_zone=False),
            'policies/quote': dict(property_id=999999999, sum_insured='1000.00', deductible='0.00', effective=today.isoformat()),
            'policies/bind': dict(policy_id=999999999), 'policies/activate': dict(policy_id=999999999),
            'claims/search': dict(status=None, fraud_only=False),
            'claims/fnol': dict(policy_id=999999999, loss_date=today.isoformat(), description='x'),
            'claims/pay': dict(claim_id=999999999, amount='1.00'),
        }
        for perm, rts in GATES.items():
            have = [r for r, ps in dbtool.PERMS.items() if perm in ps or perm == 'CUSTOMER_READ']
            lack = [r for r in dbtool.PERMS if r not in have]
            for route in rts:
                for role, expect_denied in [(have[0], False)] + ([(lack[0], True)] if lack else []):
                    tok = login(by_role[role])
                    st, body = w.post('/api/' + route, dummy[route], tok)
                    live['gate_checked'] += 1
                    if expect_denied and st != 403:
                        live['problems'].append('gate %s: role %s lacks it but %s answered HTTP %s' % (perm, role, route, st))
                    if not expect_denied and st == 403:
                        live['problems'].append('gate %s: role %s has it but %s answered 403' % (perm, role, route))
        login('demo05')                                      # restore login_keys from a normal login
    finally:
        srv.shutdown()
        srv.server_close()
        env.close()
    return live


# ============================================================================================ backend facts
def backend_facts():
    from pins import rules
    src = ''
    bdir = os.path.join(ROOT, 'backend', 'pins')
    for n in os.listdir(bdir):
        if n.endswith('.py'):
            src += read(os.path.join(bdir, n)) + '\n'
    limits = {}
    for label, n in re.findall(r"(?:require_text|optional_text)\(\w+, '([^']+)', (\d+)\)", src):
        limits[label] = int(n)
    return {
        'rules': rules, 'limits': limits,
        'referral': int(re.search(r"'uw\.referral\.sum\.insured', (\d+)", src).group(1)),
        'year_min': int(re.search(r'yb < (\d+)', src).group(1)),
    }


# ============================================================================================ client analysis
JSON_OF = {'string': 'string', 'String': 'string', 'long': 'number', 'int': 'number', 'bool': 'boolean', 'boolean': 'boolean'}


def value_type(expr, params, fl):
    """JSON type the client sends for one argument expression, from the declared type of the parameter it names."""
    e = expr.strip()
    if fl == 'java':
        m = re.match(r'^new\s+(?:Long|Integer)\((\w+)\)$', e)
        if m:
            e = m.group(1)
        else:
            m = re.match(r'^(\w+)\s*\?\s*Boolean\.TRUE\s*:\s*Boolean\.FALSE$', e)
            if m:
                e = m.group(1)
    if not re.match(r'^\w+$', e):
        return None
    for t, n in params:
        if n == e:
            return JSON_OF.get(t)
    return None


def parse_api(root):
    fl = flavour(root)
    files = client_files(root)
    api = read(files['ApiClient.cs' if fl == 'csharp' else 'ApiClient.java'])
    ms = methods(api, fl)
    by_name = dict((m.name, m) for m in ms)
    inv = 'Invoke' if fl == 'csharp' else 'invoke'
    key_re = re.compile(r'\.(Str|Long|Bool|Arr|Obj|Child)\("(\w+)"\)' if fl == 'csharp' else r'\.(str|lng|bool|arr|obj|child)\("(\w+)"\)')
    int_re = re.compile(r'\.AsLong\(\)' if fl == 'csharp' else r'\.asLong\(\)')
    helpers = [m.name for m in ms if inv not in m.body and key_re.search(m.body_orig)]
    calls = {}
    for m in ms:
        if m.name == inv:
            continue
        for c in re.finditer(r'\b%s\s*\(' % inv, m.body):
            op = c.end() - 1
            close = match(m.body, op)
            parts = split_top(m.body, m.body_orig, op + 1, close)
            route = lit(parts[0]) if parts else None
            if route is None:
                continue
            if fl == 'java':
                arr = parts[1] if len(parts) > 1 else 'new Object[0]'
                bm = mask(arr)
                b = bm.find('{')
                pairs = split_top(bm, arr, b + 1, match(bm, b)) if b >= 0 else []
            else:
                pairs = parts[1:]
            if len(pairs) % 2:
                calls['<bad>' + route] = None
                continue
            names = [lit(pairs[i]) for i in range(0, len(pairs), 2)]
            types = [value_type(pairs[i + 1], m.params, fl) for i in range(0, len(pairs), 2)]
            keys = set(k for _, k in key_re.findall(m.body_orig))
            for h in helpers:
                if re.search(r'\b%s\s*\(' % h, m.body):
                    keys |= set(k for _, k in key_re.findall(by_name[h].body_orig))
            after = m.body_orig[m.body_orig.find('(', c.start()):]
            tail = m.body_orig[c.start():]
            end = match(m.body, op)
            wants_int = bool(int_re.match(m.body_orig[end + 1:end + 14]))
            calls[route] = {'method': m.name, 'args': names, 'types': types, 'keys': keys, 'wants_int': wants_int}
    login_m = by_name.get('Login' if fl == 'csharp' else 'login')
    login_pairs = []
    if login_m:
        mm = re.search(r'(?:JsonWriter\.Object|Json\.object)\((.*?)\);', login_m.body_orig, re.S)
        if mm:
            login_pairs = re.findall(r'"(\w+)"', mm.group(1))
    return {'calls': calls, 'src': api, 'login_pairs': login_pairs, 'login_keys': set(k for _, k in key_re.findall(login_m.body_orig)) if login_m else set()}


def tiers(text, var, op):
    """[(limit, factor)] from  if (var <= N) { return F; }  chains, plus the final bare return."""
    pairs = [(int(a), int(b)) for a, b in re.findall(r'%s\s*%s\s*(\d+)\)\s*\{?\s*return\s+(\d+);' % (var, re.escape(op)), text)]
    final = re.findall(r'return\s+(\d+);\s*\}?\s*$', text.strip())
    return pairs, int(final[0]) if final else None


def find_method(files, fl, wanted):
    for name, path in files.items():
        for m in methods(read(path), fl):
            if m.name == wanted:
                return m
    return None


def analyse(root, live, facts):
    P = []
    fl = flavour(root)
    files = client_files(root)
    allsrc = dict((n, read(p)) for n, p in files.items())
    rules = facts['rules']
    info = parse_api(root)

    # ---- A-E: routes, argument names, types, keys, return kinds
    for route, c in sorted(info['calls'].items()):
        if c is None or route.startswith('<bad>'):
            P.append('client call %s has unpaired name/value arguments' % route.replace('<bad>', ''))
            continue
        if route not in live['routes']:
            P.append('client calls %s, which the backend does not expose' % route)
            continue
        sig = live['sigs'][route]
        for a in c['args']:
            if a not in sig['params']:
                P.append('%s: client sends argument "%s"; backend parameters are %s' % (route, a, sig['params']))
        for a in sig['required']:
            if a not in c['args']:
                P.append('%s: backend requires "%s" but the client does not send it' % (route, a))
        seen = live['calls'].get(route)
        if seen is None:
            P.append('%s: used by the client but not exercised by the live scenario' % route)
            continue
        for a, t in zip(c['args'], c['types']):
            want = seen['types'].get(a)
            if t is None:
                P.append('%s: cannot determine the JSON type the client sends for "%s"' % (route, a))
            elif want is not None and not (t == want or (t == 'string' and want == 'null')):
                P.append('%s: client sends "%s" as %s but the backend was exercised with %s' % (route, a, t, want))
        if set(c['args']) != set(seen['args']):
            P.append('%s: client argument set %s differs from the scenario %s' % (route, sorted(c['args']), sorted(seen['args'])))
        for k in sorted(c['keys']):
            if k not in seen['keys']:
                P.append('%s: client reads response field "%s", which no live reply contained' % (route, k))
        if c['wants_int'] and seen['kind'] != 'int':
            P.append('%s: client reads the reply as a number but the backend returned %s' % (route, seen['kind']))
    # ---- F: login and wire constants
    if sorted(info['login_pairs']) != ['password', 'username']:
        P.append('login body keys are %s, expected username and password' % info['login_pairs'])
    for k in sorted(info['login_keys']):
        if k not in (live['login_keys'] or set()):
            P.append('login: client reads "%s" which the login reply does not contain' % k)
    for needle in ('"/api/login"', '"/api/logout"', '"X-Pins-Token"', 'application/json'):
        if needle not in info['src']:
            P.append('ApiClient does not contain %s' % needle)
    # ---- G: permission gates
    used = set()
    pat = r'Session\.Can\("(\w+)"\)' if fl == 'csharp' else r'Session\.can\("(\w+)"\)'
    for n, t in allsrc.items():
        used |= set(re.findall(pat, t))
    for p in sorted(used):
        if p not in GATES:
            P.append('UI gates a button on permission %s, which this checker has not verified against the backend' % p)
    P.extend(live['problems'])
    # ---- H: rating, status machines, limits
    rat = allsrc['Rules.cs' if fl == 'csharp' else 'Rating.java']
    consts = dict((n.upper().replace('_', ''), int(v)) for n, v in re.findall(r'(?:const int|static final int)\s+(\w+)\s*=\s*(\d+)', rat))
    for n, bv in (('BASERATEBP', rules.Rating.BASE_RATE_BP), ('WOOD', 130), ('BRICK', 100), ('CONCRETE', 90), ('STEEL', 85)):
        if consts.get(n) != (bv if n.startswith('BASE') else rules.Rating.CONSTRUCTION[n]):
            P.append('rating constant %s is %s, backend has %s' % (n, consts.get(n), bv if n.startswith('BASE') else rules.Rating.CONSTRUCTION[n]))
    thr = re.search(r'(?:DefaultReferralThreshold|DEFAULT_REFERRAL_THRESHOLD)\s*=\s*(\d+)', rat)
    if not thr or int(thr.group(1)) != facts['referral']:
        P.append('default referral threshold differs from the backend default %s' % facts['referral'])
    age = find_method(files, fl, 'AgeFactor' if fl == 'csharp' else 'ageFactor')
    ded = find_method(files, fl, 'DeductibleCredit' if fl == 'csharp' else 'deductibleCredit')
    if age and ded:
        ap, af = tiers(age.body_orig, 'age', '<=')
        for years in range(0, 121):
            got = next((f for lim, f in ap if years <= lim), af)
            if got != rules.Rating.age_factor(2000 - years, 2000):
                P.append('age factor for %d years is %s, backend %s' % (years, got, rules.Rating.age_factor(2000 - years, 2000)))
                break
        dp, df = tiers(ded.body_orig, 'pct', '>=')
        for pct in range(0, 11):
            got = next((f for lim, f in dp if pct >= lim), df)
            if got != rules.Rating.deductible_credit(pct * 100, 10000):
                P.append('deductible credit at %d%% is %s, backend %s' % (pct, got, rules.Rating.deductible_credit(pct * 100, 10000)))
                break
    else:
        P.append('could not find the age/deductible factor methods')
    if not re.search(r'premium\s*\*\s*125\s*/\s*100', rat):
        P.append('flood-zone loading (x125/100) not found in the rating estimate')
    if not re.search(r'replacementValue\s*\*\s*120\s*/\s*100', rat):
        P.append('120% of replacement value rule not found')
    cr = allsrc['Rules.cs' if fl == 'csharp' else 'ClaimRules.java']
    machine = {}
    cm = find_method(files, fl, 'CanMove' if fl == 'csharp' else 'canMove')
    cmb = cm.body_orig if cm else ''
    if fl == 'csharp':
        for frm, expr in re.findall(r'case "(\w+)":\s*return ([^;]+);', cmb):
            machine[frm] = set(re.findall(r'to == "(\w+)"', expr))
    else:
        for froms, expr in re.findall(r'if \((.+?)\)\s*\{\s*return ([^;]+);', cmb):
            for f in re.findall(r'"(\w+)"\.equals\(from\)', froms):
                machine[f] = set(re.findall(r'"(\w+)"\.equals\(to\)', expr))
    want = dict((k, set(v)) for k, v in rules.ClaimStatus.TABLE.items() if v)
    if machine != want:
        P.append('claim status machine in the client %s differs from the backend %s' % (sorted(machine.items()), sorted(want.items())))
    for fn, attr in (('IsWorkable' if fl == 'csharp' else 'isWorkable', 'WORKABLE'), ('IsPayable' if fl == 'csharp' else 'isPayable', 'PAYABLE')):
        m = find_method(files, fl, fn)
        got = set(re.findall(r'"(\w+)"', m.body_orig)) if m else set()
        if got != set(getattr(rules.ClaimStatus, attr)):
            P.append('%s statuses %s differ from the backend %s' % (fn, sorted(got), sorted(getattr(rules.ClaimStatus, attr))))
    if not (rules.PolicyStatus.can('QUOTE', 'BOUND') and rules.PolicyStatus.can('BOUND', 'ACTIVE')):
        P.append('backend policy machine no longer allows QUOTE->BOUND->ACTIVE that the client assumes')
    limit_pat = re.compile(r'(?:RequireText|requireText|OptionalText|optionalText)\([^,()]+,\s*"([^"]+)",\s*(\d+)\)')
    for n, t in allsrc.items():
        for label, size in limit_pat.findall(t):
            if label in facts['limits'] and facts['limits'][label] != int(size):
                P.append('%s: limit for "%s" is %s, backend %s' % (n, label, size, facts['limits'][label]))
            if label not in facts['limits']:
                P.append('%s: field "%s" has no backend limit to compare with' % (n, label))
    yb = find_method(files, fl, 'YearBuilt' if fl == 'csharp' else 'yearBuilt')
    ym = re.search(r'y < (\d+)', yb.body_orig) if yb else None
    if not ym or int(ym.group(1)) != facts['year_min']:
        P.append('minimum year built differs from the backend (%s)' % facts['year_min'])
    # ---- I: outbox payload keys
    wb = allsrc['OutboxOps.cs' if fl == 'csharp' else 'Workbench.java']
    sy = allsrc['SyncEngine.cs' if fl == 'csharp' else 'SyncEngine.java']
    ctor = 'JsonWriter.Object' if fl == 'csharp' else 'Json.object'
    consts_op = {}
    for n, v in re.findall(r'(?:const string|static final String)\s+(\w+)\s*=\s*"([A-Z_]+)"', wb):
        consts_op[n] = v
    built = {}
    wbm, wbo = mask(wb), wb
    for e in re.finditer(r'[Ee]nqueue\s*\(\s*(?:OpTypes\.)?(\w+)\s*,', wbm):
        op = consts_op.get(e.group(1), e.group(1))
        c = wbm.find(ctor, e.end())
        o = wbm.find('(', c)
        close = match(wbm, o)
        seg = wbo[o:close + 1]
        sm = mask(seg)
        if fl == 'java':
            b = sm.find('{')
            keys = [lit(x) for x in split_top(sm, seg, b + 1, match(sm, b))][0::2]
        else:
            keys = [lit(x) for x in split_top(sm, seg, 1, len(seg) - 1)][0::2]
        built.setdefault(op, set()).update(keys)
    spec_ops = set(['CUSTOMER_CREATE', 'CUSTOMER_UPDATE', 'PROPERTY_ADD', 'CLAIM_FNOL', 'CLAIM_RESERVE', 'CLAIM_FRAUD'])
    if set(built) != spec_ops:
        P.append('queued operation types %s differ from the specification %s' % (sorted(built), sorted(spec_ops)))
    if fl == 'csharp':
        ap = find_method(files, fl, 'Apply')
        segs = re.split(r'case OpTypes\.(\w+):', ap.body_orig)
        reads = dict((consts_op.get(segs[i], segs[i]), set(re.findall(r'p\.(?:Str|Long|Bool)\("(\w+)"\)', segs[i + 1]))) for i in range(1, len(segs), 2))
    else:
        ap = find_method(files, fl, 'apply')
        segs = re.split(r'if \(Workbench\.(\w+)\.equals\(op\)\)', ap.body_orig)
        reads = dict((segs[i], set(re.findall(r'p\.(?:str|lng|bool)\("(\w+)"\)', segs[i + 1]))) for i in range(1, len(segs), 2))
    for op, ks in reads.items():
        if op in built and not ks <= built[op]:
            P.append('sync reads keys %s for %s that the queue side never writes' % (sorted(ks - built[op]), op))
    for name, body, target in (('FoldIntoPendingCreate' if fl == 'csharp' else 'foldIntoPendingCreate', wb, 'CUSTOMER_CREATE'),
                               ('ResolveConflict' if fl == 'csharp' else 'resolveConflict', sy, 'CUSTOMER_UPDATE')):
        m = find_method(files, fl, name)
        if m is None:
            P.append('method %s not found' % name)
            continue
        i = m.body.find(ctor)
        if i < 0:
            continue
        o = m.body.find('(', i)
        seg = m.body_orig[o:match(m.body, o) + 1]
        sm = mask(seg)
        if fl == 'java':
            b = sm.find('{')
            keys = set(lit(x) for x in split_top(sm, seg, b + 1, match(sm, b))[0::2])
        else:
            keys = set(lit(x) for x in split_top(sm, seg, 1, len(seg) - 1)[0::2])
        if keys != built.get(target, set()):
            P.append('%s rewrites a %s payload with keys %s, expected %s' % (name, target, sorted(keys), sorted(built.get(target, []))))
    # ---- K: era profile
    banned = ([r'\bvar\b', r'=>', r'\bfrom\s+\w+\s+in\b', r'\basync\b', r'\bawait\b', r'\bdynamic\b', r'\?\.', r'\$"', r'\bnameof\b', r'System\.Linq',
               r'Newtonsoft', r'System\.Net\.Http', r'\bNUnit\b', r'\bHttpClient\b', r'System\.Web\.Script']
              if fl == 'csharp' else
              [r'\w\s*<\s*[A-Z]\w*(?:\s*,\s*[A-Z]\w*)?\s*>', r'@\w+', r'for\s*\([^;)]*:', r'String\.format', r'StringBuilder', r'\.split\(', r'\.isEmpty\(\)',
               r'\bArrayList\b', r'\bHashMap\b', r'\bLinkedList\b', r'\bHashSet\b', r'java\.util\.List\b', r'->', r'\.contains\(', r'\.replaceAll\(',
               r'\.matches\(', r'Boolean\.parseBoolean', r'String\.join', r'\btry\s*\(', r'\benum\b', r'import\s+static', r'java\.nio', r'java\.sql',
               r'javax\.swing', r'java\.awt', r'\.\.\.'])
    for n, t in allsrc.items():
        mt = mask(t)
        for b in banned:
            hit = re.search(b, mt)
            if hit:
                P.append('%s uses "%s", which is outside the %s profile' % (n, hit.group(0), 'C# 2.0 / CF 3.5' if fl == 'csharp' else 'Java 1.3 / CLDC 1.1'))
    # ---- L: golden values in the self-test equal what the backend computes
    st_path = os.path.join(root, 'tests', 'SelfTest', 'SelfTest.cs') if fl == 'csharp' else os.path.join(root, 'tests', 'com', 'pins', 'mobile', 'SelfTest.java')
    if not os.path.exists(st_path):
        P.append('self-test file is missing: %s' % st_path)
    else:
        st = read(st_path)
        cases = re.findall(r'[rR]atingCase\((\d+)L, (\d+)L, "(\w+)", (\d+), (\d+), (true|false), (\d+)L, (true|false)\)', st)
        if len(cases) < 6:
            P.append('self-test lists %d rating cases, expected at least 6' % len(cases))
        for si, dd, cons, yb, cy, fz, prem, ref in cases:
            r = rules.Rating.rate(int(si), int(dd), cons, int(yb), int(cy), fz == 'true', facts['referral'])
            if r.premium != int(prem) or r.referral != (ref == 'true'):
                P.append('self-test golden value wrong for %s/%s/%s/%s: backend gives %s (referral %s), test expects %s (%s)' % (si, dd, cons, yb, r.premium, r.referral, prem, ref))
        for text, cents in re.findall(r'[mM]oneyCase\("([^"]+)", (\d+)L\)', st):
            if rules.Money.parse(text) != int(cents):
                P.append('self-test money golden value wrong for %s' % text)
        for text in re.findall(r'[mM]oneyBad\("([^"]*)"\)', st):
            try:
                rules.Money.parse(text)
                P.append('self-test expects "%s" to be refused but the backend accepts it' % text)
            except rules.ValidationError:
                pass
    # ---- M: project file lists every source
    if fl == 'csharp':
        proj = read(os.path.join(root, CS_DIR, 'PinsMobile.csproj'))
        listed = set(re.findall(r'<Compile Include="([^"]+)"', proj))
    else:
        proj = read(os.path.join(root, 'PinsMobile.jdp'))
        listed = set(os.path.basename(x.strip().replace('\\', '/')) for x in proj.split('[Files]')[-1].splitlines() if x.strip().endswith('.java'))
    if listed != set(files):
        P.append('project file and source folder disagree: only in project %s, only on disk %s' % (sorted(listed - set(files)), sorted(set(files) - listed)))
    # ---- N: honesty markers
    must = (['SqlCeStore.cs'] if fl == 'csharp' else ['PersistentStoreImpl.java', 'UiKit.java', 'PinsApp.java', 'HomeScreens.java', 'CustomerScreens.java', 'PolicyClaimScreens.java'])
    for n in must:
        if 'UNVERIFIED' not in allsrc.get(n, ''):
            P.append('%s uses an unverified platform API but carries no UNVERIFIED marker' % n)
    # ---- O: secrets
    for n, t in allsrc.items():
        if re.search(r'(?i)(password|secret|token)\s*=\s*"[^"]{4,}"', t):
            P.append('%s looks like it contains a hard-coded credential' % n)
    if fl == 'java':
        P.extend(java_xref(root, files, allsrc))
    return P


# ============================================================================================ Java cross-reference
def java_classes(allsrc):
    """class name -> {'methods': {name: set(arities)}, 'fields': set(names)}"""
    out = {}
    for n, t in allsrc.items():
        m = mask(t)
        for c in re.finditer(r'\b(?:class|interface)\s+(\w+)[^{;]*\{', m):
            close = match(m, c.end() - 1)
            body_m, body_o = m[c.end() - 1:close + 1], t[c.end() - 1:close + 1]
            d = out.setdefault(c.group(1), {'methods': {}, 'fields': set()})
            for h in re.finditer(r'(?:^|[;{}\s])(?:public|private|protected|static|final|synchronized|abstract|\s)*[\w\[\].]+\s+(\w+)\s*\(([^)]*)\)\s*(?:throws\s+[\w., ]+)?\s*[{;]', body_m):
                if h.group(1) in ('if', 'for', 'while', 'switch', 'catch', 'return', 'new', 'synchronized'):
                    continue
                params = [x for x in h.group(2).split(',') if x.strip()]
                d['methods'].setdefault(h.group(1), set()).add(len(params))
            for f in re.finditer(r'(?:public|private|protected|static|final)[\w\s\[\].]*?\s(\w+)\s*(?:=|;)', body_m):
                d['fields'].add(f.group(1))
    return out


def java_xref(root, files, allsrc):
    P = []
    cls = java_classes(allsrc)
    target = {'bench': 'Workbench', 'api': 'ApiClient', 'sync': 'SyncEngine', 'store': 'Store'}
    statics = ['Session', 'UiKit', 'Money', 'Dates', 'Validators', 'Rating', 'ClaimRules', 'Json']
    for n, t in allsrc.items():
        mt = mask(t)
        for m in re.finditer(r'(?<!new )(?<!new\s)\b(Session\.(?:bench|api|sync|store)|%s)\.(\w+)\s*(\()?' % '|'.join(statics), mt):
            recv, name, paren = m.group(1), m.group(2), m.group(3)
            owner = target[recv.split('.')[1]] if '.' in recv else recv
            if owner not in cls:
                continue
            if paren:
                o = m.end() - 1
                args = split_top(mt, t, o + 1, match(mt, o))
                if name not in cls[owner]['methods']:
                    P.append('%s calls %s.%s(), which does not exist' % (n, owner, name))
                elif len(args) not in cls[owner]['methods'][name]:
                    P.append('%s calls %s.%s with %d argument(s); declared arities %s' % (n, owner, name, len(args), sorted(cls[owner]['methods'][name])))
            elif name not in cls[owner]['fields'] and name not in cls[owner]['methods'] and name not in ('class',):
                P.append('%s uses %s.%s, which is not declared' % (n, owner, name))
        known = set(cls) | set(re.findall(r'^import\s+[\w.]*\.(\w+);', t, re.M)) | set(['Object', 'String', 'Thread', 'Runnable', 'Long', 'Integer', 'Double', 'Boolean', 'StringBuffer', 'Vector', 'Hashtable', 'Date', 'RuntimeException', 'Exception', 'Customer', 'Policy', 'Claim', 'Property', 'OutboxItem', 'SyncReport', 'UserInfo'])
        for m in re.finditer(r'\bnew\s+(\w+)\s*[(\[]', mt):
            if m.group(1) not in known and m.group(1) not in ('int', 'long', 'byte', 'char', 'boolean', 'MenuItem', 'Job'):
                P.append('%s creates new %s, which is neither declared nor imported' % (n, m.group(1)))
        for im in re.finditer(r'^import\s+com\.pins\.mobile\.Models\.(\w+);', t, re.M):
            if im.group(1) not in cls:
                P.append('%s imports Models.%s, which does not exist' % (n, im.group(1)))
        # anonymous classes may only capture final locals and parameters
        for ms in methods(t, 'java'):
            nonfinal = set()
            for ty, nm in ms.params:
                pass
            hdr = t[ms.start:ms.start + 400]
            hp = re.search(r'\(([^)]*)\)', hdr)
            for p in [x.strip() for x in (hp.group(1) if hp else '').split(',') if x.strip()]:
                if not p.startswith('final '):
                    nonfinal.add(p.split()[-1])
            for d in re.finditer(r'(?:^|[;{}]\s*)(final\s+)?(?:[A-Z]\w*(?:\[\])*|int|long|boolean)\s+(\w+)\s*(?==|;)', ms.body_orig, re.M):
                if not d.group(1):
                    nonfinal.add(d.group(2))
            for a in re.finditer(r'new\s+(?:UiKit\.Job|Runnable|Thread|MenuItem)\s*\([^)]*\)\s*\{', ms.body):
                close = match(ms.body, a.end() - 1)
                block = ms.body[a.end() - 1:close + 1]
                inner = set(x.group(1) for x in re.finditer(r'(?:^|[;{}(]\s*)(?:final\s+)?(?:[A-Z]\w*(?:\[\])*|int|long|boolean|String)\s+(\w+)\s*(?==|;|\))', block, re.M))
                for nm in nonfinal - inner:
                    if re.search(r'(?<![\w.])%s\b' % re.escape(nm), block):
                        P.append('%s: anonymous class in %s() uses non-final local/parameter "%s" (Java 1.3 requires final)' % (n, ms.name, nm))
    return P


# ============================================================================================ driver
def report(title, problems):
    print('%s  %s' % ('PASS' if not problems else 'FAIL', title))
    for p in problems:
        print('      - ' + p)


def mutations(fl):
    cs = fl == 'csharp'
    api = 'ApiClient.cs' if cs else 'ApiClient.java'
    rat = 'Rules.cs' if cs else 'Rating.java'
    cr = 'Rules.cs' if cs else 'ClaimRules.java'
    wb = 'OutboxOps.cs' if cs else 'Workbench.java'
    sy = 'SyncEngine.cs' if cs else 'SyncEngine.java'
    scr = 'MainForms.cs' if cs else 'HomeScreens.java'
    out = [
        ('route name misspelt', api, '"customers/search"', '"customers/serch"'),
        ('argument name misspelt', api, '"fraud_only"', '"fraudonly"'),
        ('response field name misspelt', api, '"reserve_amt"', '"reserve_amount"'),
        ('argument sent with the wrong JSON type', api, 'bool floodZone' if cs else 'boolean floodZone', 'string floodZone' if cs else 'String floodZone'),
        ('rating constant changed', rat, 'BaseRateBp = 35' if cs else 'BASE_RATE_BP = 35', 'BaseRateBp = 36' if cs else 'BASE_RATE_BP = 36'),
        ('claim status machine changed', cr, 'return to == "CLOSED";' if cs else 'return "CLOSED".equals(to);', 'return to == "OPEN";' if cs else 'return "OPEN".equals(to);'),
        ('field limit changed', wb, '"Name", 80', '"Name", 90'),
        ('permission gate renamed', scr if cs else 'PolicyClaimScreens.java', 'Session.Can("CLAIM_WRITE")' if cs else 'Session.can("CLAIM_PAY")', 'Session.Can("CLAIM_WRITES")' if cs else 'Session.can("CLAIM_PAYS")'),
        ('sync reads a payload key nobody writes', sy, 'p.Str("reserve")' if cs else 'p.str("reserve")', 'p.Str("reserv")' if cs else 'p.str("reserv")'),
        ('modern language feature added', wb, 'using System;' if cs else 'package com.pins.mobile;', 'using System;\nclass Z { void M() { var q = 1; } }' if cs else 'package com.pins.mobile;\nclass Z { java.util.ArrayList a; }'),
        ('source file dropped from the project file', None, None, None),
    ]
    if not cs:
        out.append(('call to a method that does not exist', 'HomeScreens.java', 'Session.sync.run()', 'Session.sync.runAll()'))
    else:
        out.append(('payload key written but never read mismatch', wb, '"claim_id", claim.ClaimId, "reserve", text', '"claim_id", claim.ClaimId, "reserv", text'))
    return out


def prove_mutations(live, facts):
    fl = flavour(ROOT)
    baseline = analyse(ROOT, dict(live, problems=[]), facts)
    caught = 0
    muts = mutations(fl)
    for label, fname, old, new in muts:
        tmp = tempfile.mkdtemp(prefix='pins-mut-')
        try:
            shutil.copytree(os.path.join(ROOT, 'src'), os.path.join(tmp, 'src'))
            shutil.copytree(os.path.join(ROOT, 'tests'), os.path.join(tmp, 'tests'), ignore=shutil.ignore_patterns('py', '__pycache__'))
            for extra in ('PinsMobile.jdp',):
                if os.path.exists(os.path.join(ROOT, extra)):
                    shutil.copy(os.path.join(ROOT, extra), tmp)
            d = os.path.join(tmp, CS_DIR if fl == 'csharp' else JAVA_DIR)
            if fname is None:
                if fl == 'csharp':
                    p = os.path.join(d, 'PinsMobile.csproj')
                    t = read(p)
                    t = t.replace('    <Compile Include="UiKit.cs" />\n', '').replace('    <Compile Include="UiKit.cs" />\r\n', '')
                else:
                    p = os.path.join(tmp, 'PinsMobile.jdp')
                    t = read(p).replace('src\\com\\pins\\mobile\\UiKit.java\n', '').replace('src\\com\\pins\\mobile\\UiKit.java\r\n', '')
                with io.open(p, 'w', encoding='utf-8', newline='') as f:
                    f.write(t)
            else:
                p = os.path.join(d, fname)
                t = read(p)
                if old not in t:
                    print('FAIL  mutation "%s": the text to mutate was not found in %s (update tools/qa/contract-check.py)' % (label, fname))
                    continue
                with io.open(p, 'w', encoding='utf-8', newline='') as f:
                    f.write(t.replace(old, new, 1))
            problems = [x for x in analyse(tmp, dict(live, problems=[]), facts) if x not in baseline]     # only problems the clean tree does not have
            if problems:
                caught += 1
                print('CAUGHT  mutation "%s" -> %d problem(s)' % (label, len(problems)))
            else:
                print('MISSED  mutation "%s" was not detected' % label)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print('%d of %d mutations caught' % (caught, len(muts)))
    return caught == len(muts)


def write_contract(live, facts):
    """docs/modernization/API_CONTRACT.md: what this client sends and reads, per route, next to what the live backend accepted and returned."""
    info = parse_api(ROOT)
    fl = flavour(ROOT)
    lines = ['# API contract used by the %s client' % ('Windows Mobile (C#)' if fl == 'csharp' else 'BlackBerry (Java ME)'), '',
             'Generated by `python -W ignore -I tools/qa/contract-check.py --write-contract` from (a) the client source and (b) a live scenario run against',
             'the real backend in this repository. It lists %d of the backend\'s %d routes: only the ones this client calls.' % (len(info['calls']), len(live['routes'])), '',
             'Wire format: see `docs/CLIENT_SPEC.md` section 2. Money goes out as decimal strings and comes back as integer cents.', '',
             '| Route | Arguments the client sends (JSON type) | Backend signature (required in bold) | Reply | Response fields the client reads |',
             '| --- | --- | --- | --- | --- |']
    for route, c in sorted(info['calls'].items()):
        sig = live['sigs'][route]
        seen = live['calls'][route]
        args = ', '.join('`%s` (%s)' % (a, t or '?') for a, t in zip(c['args'], c['types'])) or '-'
        sg = ', '.join(('**%s**' % p) if p in sig['required'] else p for p in sig['params']) or '-'
        reply = {'int': 'new id (integer)', 'null': 'null', 'array': 'array', 'object': 'object'}.get(seen['kind'], seen['kind'])
        lines.append('| `%s` | %s | %s | %s | %s |' % (route, args, sg, reply, ', '.join('`%s`' % k for k in sorted(c['keys'])) or '-'))
    lines += ['', '`/api/login` body keys: %s. Reply fields read: %s.' % (', '.join('`%s`' % k for k in sorted(info['login_pairs'])), ', '.join('`%s`' % k for k in sorted(info['login_keys']))),
              '', 'Permission gates probed live (%d probes: a role with the permission is not refused, a role without it gets HTTP 403): %s.' % (live['gate_checked'], ', '.join('`%s`' % g for g in sorted(GATES))), '']
    path = os.path.join(ROOT, 'docs', 'modernization', 'API_CONTRACT.md')
    with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines))
    print('wrote %s (%d routes)' % (path, len(info['calls'])))


def main(argv):
    fl = flavour(ROOT)
    print('Client flavour: %s   backend: %s' % ('C# / .NET Compact Framework' if fl == 'csharp' else 'Java ME / BlackBerry JDE', os.path.join(ROOT, 'backend')))
    live = run_live()
    facts = backend_facts()
    print('Live scenario: %d routes exercised over HTTP, %d permission gate probes, backend exposes %d routes' % (len(live['calls']), live['gate_checked'], len(live['routes'])))
    problems = analyse(ROOT, live, facts)
    report('client source versus live backend, rules and project files', problems)
    ok = not problems
    if '--write-contract' in argv and ok:
        write_contract(live, facts)
    if '--mutate' in argv:
        ok = prove_mutations(live, facts) and ok
    print('%d problem(s)' % len(problems))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
