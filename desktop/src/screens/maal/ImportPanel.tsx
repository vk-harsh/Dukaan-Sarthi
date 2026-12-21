import { useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, Notice, pick, Select } from '../../ui/kit';
import { BackButton } from './BackButton';
import { errorText } from './format';
import { LoadState } from './LoadState';
import { useLoad } from './useLoad';

interface ImportResult {
  created: number;
  skipped_existing: number;
  errors: string[]; // "product name: reason"
}

export function ImportPanel({ uiLang, onBack, onImported }: { uiLang: UILanguage; onBack: () => void; onImported: () => Promise<void> }) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { request } = useApi();
  const { data, error: loadError, reload } = useLoad<{ tables: string[] }>('/api/tables');
  const files = data?.tables.filter((name) => name !== 'shop_sales' && name !== 'shop_stock') ?? [];
  const [chosen, setChosen] = useState('');
  const [withStock, setWithStock] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<ImportResult | null>(null);

  const run = async () => {
    setBusy(true);
    setError('');
    setResult(null);
    try {
      setResult(await request<ImportResult>('post', '/api/products/import', { table_name: chosen || files[0], include_stock: withStock }));
      await onImported();
    } catch (e) {
      setError(errorText(e, uiLang));
    } finally {
      setBusy(false);
    }
  };
  const inWords = (line: string) => {
    const cut = line.lastIndexOf(': ');
    return `${line.slice(0, cut)}: ${errorText(line.slice(cut + 2), uiLang)}`;
  };

  return (
    <Card title={t('File se maal laayein', 'फ़ाइल से माल लाएँ', 'Import inventory from file')} action={<BackButton uiLang={uiLang} onClick={onBack} autoFocus />}>
      {!data && <LoadState error={loadError} retry={reload} uiLang={uiLang} />}
      {data && files.length === 0 && (
        <Empty>
          {t(
            'Abhi koi file nahi dali gayi hai. Pehle Excel ya CSV file app mein daalein, phir yahan aayein.',
            'अभी कोई फ़ाइल नहीं डाली गई है। पहले Excel या CSV फ़ाइल ऐप में डालें, फिर यहाँ आएँ।',
            'No files imported yet. First upload an Excel or CSV file, then return here.'
          )}
        </Empty>
      )}
      {files.length > 0 && (
        <div className="space-y-4">
          <p>
            {t(
              'File ke maal, daam aur barcode list mein jud jayenge. Jo maal pehle se hai wo nahi badlega.',
              'फ़ाइल के माल, दाम और बारकोड लिस्ट में जुड़ जाएँगे। जो माल पहले से है वह नहीं बदलेगा।',
              'Items, prices, and barcodes from the file will be added. Existing items will not be overwritten.'
            )}
          </p>
          <Select
            label={t('Kaunsi file', 'कौन सी फ़ाइल', 'Choose file')}
            data-sarthi-id="maal.import.file"
            value={chosen || files[0]}
            onChange={(e) => setChosen(e.target.value)}
          >
            {files.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
          <label className="flex min-h-[44px] items-center gap-3">
            <input
              type="checkbox"
              className="h-6 w-6"
              data-sarthi-id="maal.import.with_stock"
              checked={withStock}
              onChange={(e) => setWithStock(e.target.checked)}
            />
            {t('Stock ki ginti bhi file se lein', 'स्टॉक की गिनती भी फ़ाइल से लें', 'Also import stock quantities')}
          </label>
          <Button tone="primary" disabled={busy} data-sarthi-id="maal.import.run" onClick={run}>
            {busy ? t('Maal jud raha hai...', 'माल जुड़ रहा है...', 'Importing…') : t('Maal laayein', 'माल लाएँ', 'Import items')}
          </Button>
          {error && <Notice kind="error">{error}</Notice>}
          {result && (
            <Notice kind={result.errors.length ? 'warning' : 'good'}>
              <p className="font-semibold">{t(`Naye maal jude: ${result.created}`, `नए माल जुड़े: ${result.created}`, `Items added: ${result.created}`)}</p>
              {result.skipped_existing > 0 && (
                <p>{t(`Pehle se the, isliye nahi badle: ${result.skipped_existing}`, `पहले से थे, इसलिए नहीं बदले: ${result.skipped_existing}`, `Skipped existing items: ${result.skipped_existing}`)}</p>
              )}
              {result.errors.length > 0 && (
                <>
                  <p>{t('Yeh nahi jude:', 'ये नहीं जुड़े:', 'Could not import:')}</p>
                  <ul className="list-disc pl-6">
                    {result.errors.map((line) => (
                      <li key={line}>{inWords(line)}</li>
                    ))}
                  </ul>
                  {result.errors.length === 20 && <p>{t('Aur bhi ho sakte hain. Inhe theek karke phir laayein.', 'और भी हो सकते हैं। इन्हें ठीक करके फिर लाएँ।', 'There may be more. Fix these and import again.')}</p>}
                </>
              )}
            </Notice>
          )}
        </div>
      )}
    </Card>
  );
}
