"""Does the fair-price check have teeth? Pay-the-bill-as-is and three deliberately broken deciders must be caught."""
import sys, copy, json, collections
sys.argv = ['x']; sys.path.insert(0, '../billkul-demo/build'); sys.path.insert(0, '.')
import bake
from billkul import decide as dmod, match as mm
real = bake.decide
def run(dec, label):
    bake.decide = dec
    st = {"states": 0, "settled": 0, "overcharging": 0, "overpaid": [], "overheld": []}; un = collections.Counter(); qs = collections.Counter()
    def walk(n):
        if 'q' in n:
            if 'a' not in n: un['unsettled leaf'] += 1
            for x in (n.get('a') or {}).values(): walk(x)
    for c, cfg in bake.CASES.items():
        ext = json.load(open(f'cases/{c}/out/result.json', encoding='utf-8'))['extracted']; S = bake.Strings(); mt = bake.recorder({})
        for r in cfg['rates']:
            for q in cfg['qtys']:
                for f in bake.FREIGHT:
                    n = bake.solve(c, bake.edit_bill(ext, r, q, f), mt, S, st, (r, q, f)); walk(n)
                    def ids(n):
                        if 'q' in n: qs[c + ' ' + S.items[n['q']['id']].split(':')[0]] += 1
                        for x in (n.get('a') or {}).values(): ids(x)
                    ids(n)
    print(f"{label:34s} settled {st['settled']:6d} overpaid {len(st['overpaid']):6d} over-held {len(st['overheld']):5d} {dict(un)}")
    return qs
def tamper(fn):
    def dec(ext, *a, **k):
        d = real(ext, *a, **k); fn(ext, d); return d
    return dec
def pay_all(ext, d): d['payment_voucher']['amount'] = ext['invoice']['total']
def pay_rate(ext, d): d['payment_voucher']['amount'] += 1 * ext['invoice']['lines'][0]['qty'] if d['payment_voucher']['withheld'] else 0
def no_freight(ext, d): d['payment_voucher']['amount'] += ext['invoice']['freight'] if ext['agreement']['freight_by'] == 'supplier' else 0
def over(ext, d): d['payment_voucher']['amount'] -= 5 if d['payment_voucher']['withheld'] else 0
qs = run(real, 'real decide.py')
run(tamper(pay_all), 'broken: pays every bill as billed')
run(tamper(pay_rate), 'broken: Rs 1 a unit too much')
run(tamper(no_freight), 'broken: misses freight')
run(tamper(over), 'broken: holds Rs 5 too much')
print('questions met:', dict(qs))
