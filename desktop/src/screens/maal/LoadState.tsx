import { useEffect, useState } from 'react';
import type { UILanguage } from '../../i18n/strings';
import { Button, Notice, pick } from '../../ui/kit';
import { errorText } from './format';

/** What to show while there is no data yet, or when fresh data could not be loaded. */
export function LoadState({ error, retry, uiLang }: { error: unknown; retry: () => void; uiLang: UILanguage }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 4000);
    return () => window.clearTimeout(timer);
  }, []);

  if (error) {
    return (
      <Notice kind="error">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>{errorText(error, uiLang)}</span>
          <Button onClick={retry}>{pick(uiLang, 'Phir koshish karein', 'फिर कोशिश करें', 'Try again')}</Button>
        </div>
      </Notice>
    );
  }
  return (
    <p role="status" className="py-8 text-center text-base text-slate-600 dark:text-slate-400">
      {slow
        ? pick(uiLang, 'Thoda time lag raha hai, ruk jaiye...', 'थोड़ा समय लग रहा है, रुकिए...', 'Taking a moment, please wait…')
        : pick(uiLang, 'Khul raha hai...', 'खुल रहा है...', 'Loading…')}
    </p>
  );
}
