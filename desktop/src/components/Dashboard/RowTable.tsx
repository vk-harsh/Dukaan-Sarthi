import { showValue } from '../../ui/kit';
import { withoutCostFields } from './useAnalysis';

/** Any rows, first 50. Staff never see cost, profit or margin columns. */
export function RowTable({ rows, isStaff, label }: { rows: Record<string, unknown>[]; isStaff: boolean; label: string }) {
  const visible = (isStaff ? rows.map(withoutCostFields) : rows).slice(0, 50);
  if (visible.length === 0) return null;
  const columns = Object.keys(visible[0]);
  return (
    <div className="max-h-80 overflow-auto" tabIndex={0} role="region" aria-label={label} data-agent-id="table-preview">
      <table className="w-full text-left text-sm">
        <thead className="sticky top-0 bg-slate-100 dark:bg-slate-800">
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col" className="px-3 py-2 font-semibold">
                {c.replace(/_/g, ' ')}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visible.map((row, i) => (
            <tr key={i} className="border-t border-slate-200 dark:border-slate-700">
              {columns.map((c) => (
                <td key={c} className={`px-3 py-2 ${typeof row[c] === 'number' ? 'tabular-nums' : ''}`}>
                  {showValue(c, row[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
