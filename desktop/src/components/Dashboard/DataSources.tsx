import { useEffect, useRef, useState } from 'react';
import { FiUploadCloud } from 'react-icons/fi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Button, Card, Notice, pick, Select } from '../../ui/kit';
import { RowTable } from './RowTable';
import type { Analysis } from './useAnalysis';

const SAMPLE_LABELS: Record<string, string> = {
  'general_store_sales.csv': 'General Store',
  'supermart_2yr_sales.csv': '2-Yr Supermart',
  'supermart_large_sales.csv': 'Large Supermart',
  'inventory.xlsx': 'Inventory',
  'sales_data.csv': 'Sample Sales',
  'tally_export.csv': 'Tally Export',
};

interface DataSourcesProps {
  analysis: Analysis;
  isStaff: boolean;
  uiLang: UILanguage;
  onAnalyse: () => void;
}

export function DataSources({ analysis, isStaff, uiLang, onAnalyse }: DataSourcesProps) {
  const [samples, setSamples] = useState<string[]>([]);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    analysis
      .listSamples()
      .then((r) => setSamples(r.datasets))
      .catch(() => undefined); // own files still work
  }, []);

  const chooseFile = async () => {
    if (!window.dukaanAPI?.isElectron) return fileInput.current?.click();
    const chosen = await window.dukaanAPI.openFileDialog();
    if (chosen) await analysis.importPath(chosen);
  };

  const tableName = (t: string) =>
    t === 'shop_sales'
      ? pick(uiLang, 'Meri dukaan ki bikri', 'मेरी दुकान की बिक्री', 'My shop sales')
      : t === 'shop_stock'
        ? pick(uiLang, 'Meri dukaan ka maal', 'मेरी दुकान का माल', 'My shop inventory')
        : t;

  return (
    <div className="space-y-4">
      {analysis.error && <Notice kind="error">{sanitizeUiError(analysis.error, uiLang)}</Notice>}
      <Card title={pick(uiLang, 'Apni Excel, CSV ya Tally file laayein', 'अपनी Excel, CSV या Tally फ़ाइल लाएँ', 'Import Excel, CSV, or Tally file')}>
        <div
          data-agent-id="drop-zone"
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const file = e.dataTransfer.files[0];
            if (file) void analysis.uploadFile(file);
          }}
          className={`flex flex-col items-center gap-3 rounded-xl border-2 border-dashed p-6 text-center ${
            dragging ? 'border-brand-600 bg-brand-50 dark:bg-slate-800' : 'border-slate-300 dark:border-slate-600'
          }`}
        >
          <input
            ref={fileInput}
            data-agent-id="file-input"
            type="file"
            accept=".csv,.xlsx,.xls"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void analysis.uploadFile(file);
              e.target.value = '';
            }}
          />
          <FiUploadCloud aria-hidden="true" className="h-8 w-8 text-brand-600" />
          <p>
            {pick(
              uiLang,
              'File yahan chhodein, ya button dabaiye. File isi computer par rehti hai.',
              'फ़ाइल यहाँ छोड़ें, या बटन दबाइए। फ़ाइल इसी कंप्यूटर पर रहती है।',
              'Drop a file here, or click the button. Your file stays on this computer.'
            )}
          </p>
          <Button
            tone="primary"
            data-agent-id="ingest-btn"
            data-sarthi-id="data.choose_file"
            disabled={analysis.loading}
            onClick={() => void chooseFile()}
          >
            {pick(uiLang, 'File chuno', 'फ़ाइल चुनो', 'Choose file')}
          </Button>
        </div>
        {analysis.healthReport && analysis.healthReport.warnings.length > 0 && (
          <div className="mt-3" data-agent-id="import-health-banner">
            <Notice kind="warning">{analysis.healthReport.warnings.join(' · ')}</Notice>
          </div>
        )}
      </Card>

      {analysis.tables.length > 0 && (
        <Card data-agent-id="table-list">
          <div className="mb-4 flex flex-wrap items-end gap-3">
            <Select
              label={pick(uiLang, 'Kaunsa data dekhna hai', 'कौन सा डेटा देखना है', 'Choose dataset')}
              data-agent-id="ingest-table-select"
              data-sarthi-id="data.table"
              value={analysis.selectedTable}
              onChange={(e) => analysis.selectTable(e.target.value)}
              className="min-w-64"
            >
              {analysis.tables.map((t) => (
                <option key={t} value={t}>
                  {tableName(t)}
                </option>
              ))}
            </Select>
            <Button data-sarthi-id="data.analyse" onClick={onAnalyse}>
              {pick(uiLang, 'Is data se sawaal poochho', 'इस डेटा से सवाल पूछो', 'Ask questions about this data')}
            </Button>
          </div>
          <RowTable rows={analysis.rows} isStaff={isStaff} label={pick(uiLang, 'Data ki jhalak', 'डेटा की झलक', 'Data preview')} />
        </Card>
      )}

      {samples.length > 0 && (
        <Card title={pick(uiLang, 'Demo Data se seekhein', 'डेमो डेटा से सीखें', 'Try with demo data')}>
          <p className="mb-3">{pick(uiLang, 'Yeh asli dukaan ka data nahi hai.', 'यह असली दुकान का डेटा नहीं है।', 'This is sample data, not your real shop records.')}</p>
          <div className="flex flex-wrap gap-2">
            {samples.map((name) => (
              <Button
                key={name}
                data-sarthi-id={`data.demo.${name}`}
                disabled={analysis.loading}
                onClick={() => void analysis.loadSample(name)}
              >
                {SAMPLE_LABELS[name] ?? name}
              </Button>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
