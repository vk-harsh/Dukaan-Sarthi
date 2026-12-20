from test_upgrades_v2 import client


def test_account_history(client):
    for action, amount in [('udhaar_debit', 21.50), ('payment_credit', 1.25)]:
        body = dict(customer="Kiran", item="Rice", quantity=1, unit="kg",
                    action=action, amount=amount, confirmed=True, idempotency_key=action)
        for _ in range(2):
            assert client.post('/api/khata/commit', json=body).status_code == 200
    account = client.get('/api/khata/account', params={'customer': 'kiran'}).json()
    assert [e['balance'] for e in account['entries']] == [21.50, 20.25]
    assert account['balance'] == 20.25

