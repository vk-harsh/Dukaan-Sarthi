import { useRef } from 'react';
import { FiPrinter } from 'react-icons/fi';
import type { UILanguage } from '../../i18n/strings';
import { Button, pick } from '../../ui/kit';
import { Dialog } from './Dialog';

export function PrintDialog({ html, uiLang, onClose }: { html: string; uiLang: UILanguage; onClose: () => void }) {
  const frame = useRef<HTMLIFrameElement>(null);
  return (
    <div data-sarthi-id="btn.print_bill"><Dialog wide title={pick(uiLang, 'Bill print karein', 'बिल प्रिंट करें', 'Print bill')} onClose={onClose}>
      <div className="mb-3 flex flex-wrap gap-2">
        <Button
          tone="primary"
          data-sarthi-id="billing.print_now"
          onClick={() => frame.current?.contentWindow?.print()}
        >
          <FiPrinter aria-hidden /> {pick(uiLang, 'Print karein', 'प्रिंट करें', 'Print')}
        </Button>
        <Button data-sarthi-id="billing.print_close" onClick={onClose}>
          {pick(uiLang, 'Close', 'बंद करें', 'Close')}
        </Button>
      </div>
      <iframe
        ref={frame}
        title="A4 Bill Receipt"
        srcDoc={html}
        className="h-[65vh] w-full rounded-lg border border-slate-300 bg-white"
      />
    </Dialog></div>
  );
}
