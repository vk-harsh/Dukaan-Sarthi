from test_upgrades_v2 import client
from test_connected_core import shop


def test_account_history(client):
    for action, amount in [('udhaar_debit', 21.50), ('payment_credit', 1.25)]:
        body = dict(customer="Kiran", item="Rice", quantity=1, unit="kg",
                    action=action, amount=amount, confirmed=True, idempotency_key=action)
        for _ in range(2):
            assert client.post('/api/khata/commit', json=body).status_code == 200
    account = client.get('/api/khata/account', params={'customer': 'kiran'}).json()
    assert [e['balance'] for e in account['entries']] == [21.50, 20.25]
    assert account['balance'] == 20.25


def test_mixed_counter(shop):
    import random
    rng = random.Random(75)
    pid = shop.inv.create_product(dict(product_name="Rice", opening_stock=500, unit_price=100))["id"]
    stock, cash, owed = 500, 0, 0
    for i in range(100):
        mode = rng.choice(["cash", "udhaar", "upi"])
        qty = rng.randint(1, 4)
        bill = shop.sell(pid, qty, payment_mode=mode, customer_name="Kiran", idempotency_key=str(i))
        if rng.random() < .25:
            shop.ops.cancel_bill(bill["invoice_no"], "mistake")
        else:
            stock -= qty
            cash += (mode == "cash") * qty * 100
            owed += (mode == "udhaar") * qty * 100
        assert (shop.stock(pid), shop.cash(), shop.owed("Kiran")) == (stock, cash, owed)


def test_spreadsheet_text(tmp_path):
    import csv
    from bi_engine.insights import InsightAndExportSkill
    exporter = object.__new__(InsightAndExportSkill)
    exporter.export_dir = tmp_path
    file = exporter._export_data([{"=label": "  =1+1", "amount": -4}], "csv", "")
    with open(file, encoding="utf-8") as stream:
        assert list(csv.reader(stream)) == [["'=label", "amount"], ["'  =1+1", "-4"]]


def test_staff_route_smoke(client):
    import main
    import re
    from unittest.mock import patch
    failures = []
    with patch.object(main, "_current_role", return_value="staff"):
        for url, methods in main.app.openapi()["paths"].items():
            if not url.startswith('/api/'):
                continue
            path = re.sub(r'{[^}]+}', '99999', url)
            for method in map(str.upper, methods):
                try:
                    res = client.request(method, path, json=[] if method != "GET" else None)
                    if res.status_code >= 500:
                        failures.append((method, path, res.status_code))
                except Exception as exc:
                    failures.append((method, path, str(exc)[:120]))
    assert not failures, str(failures)



def test_midnight(shop, monkeypatch):
    pid = shop.inv.create_product(dict(product_name="Tea", opening_stock=5, unit_price=100))["id"]
    for day, qty in [("2026-12-31", 1), ("2027-01-01", 2)]:
        monkeypatch.setattr(shop.ops, "_today_str", lambda business_date=None: business_date or day)
        shop.sell(pid, qty)
        assert shop.ops.daybook_summary(day)["expected_cash"] == qty * 100
    assert shop.stock(pid) == 2
