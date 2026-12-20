import { useCallback, useEffect, useState } from 'react';
import type { Bill, CatalogItem, KhataBalance, PackField, PackList } from '../../api/contract';
import { useApi, useBilling } from '../../hooks/useApi';

type Part = 'catalog' | 'bills' | 'customers' | 'khata' | 'packs';

/** Everything the billing screen reads. Each part may fail alone; `failed` says which did. */
export function useBillData(activeTable: string) {
  const { request } = useApi();
  const { getCatalog, listBills } = useBilling();
  const [catalog, setCatalog] = useState<CatalogItem[] | null>(null);
  const [bills, setBills] = useState<Bill[]>([]);
  const [names, setNames] = useState<string[]>([]);
  const [balances, setBalances] = useState<KhataBalance[]>([]);
  const [billFields, setBillFields] = useState<PackField[]>([]);
  const [failed, setFailed] = useState<Part[]>([]);

  const refresh = useCallback(async () => {
    const parts: Record<Part, Promise<void>> = {
      catalog: getCatalog(activeTable).then((r) => setCatalog(r.items)),
      bills: listBills(50).then((r) => setBills(r.bills)),
      customers: request<{ customers: Array<{ name: string }> }>('get', '/api/customers').then((r) =>
        setNames(r.customers.map((c) => c.name))
      ),
      khata: request<{ balances: KhataBalance[] }>('get', '/api/khata/balances').then((r) => setBalances(r.balances)),
      packs: request<PackList>('get', '/api/packs').then((r) =>
        setBillFields(r.packs.find((p) => p.id === r.active)?.bill_fields ?? [])
      ),
    };
    const results = await Promise.allSettled(Object.values(parts));
    setFailed((Object.keys(parts) as Part[]).filter((_, i) => results[i].status === 'rejected'));
  }, [activeTable, getCatalog, listBills, request]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { catalog, bills, names, balances, billFields, failed, refresh };
}
