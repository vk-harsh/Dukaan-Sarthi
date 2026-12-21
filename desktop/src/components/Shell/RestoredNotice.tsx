import { useState } from 'react';
import { localeFor, type UILanguage } from '../../i18n/strings';
import { Button, Notice, pick } from '../../ui/kit';

export const RESTORED_NOTE = 'dukaan.restored';
const SEEN = 'dukaan.restore_outcome_seen';

interface Props {
  uiLang: UILanguage;
  scope: string;
  /** What the start-up did about a restore that was cut off. */
  outcome?: 'completed' | 'rolled_back' | 'discarded' | null;
}

/** Says once, after the app has opened again, which records are open now. */
export function RestoredNotice({ uiLang, scope, outcome }: Props) {
  const [note, setNote] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem(RESTORED_NOTE) || 'null') as { shop: string | null; made: number } | null;
    } catch {
      return null;
    }
  });
  const [seen, setSeen] = useState(() => localStorage.getItem(SEEN));
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const mark = `${scope}:${outcome}`;
  const interrupted = Boolean(outcome) && seen !== mark;
  if (!note && !interrupted) return null;

  let text: string;
  if (note) {
    const made = new Date(note.made * 1000).toLocaleString(localeFor(uiLang), { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
    const shop = note.shop ? `${note.shop}, ` : '';
    text = t(
      `Backup wapas aa gaya: ${shop}${made}. Purana data bhi backup mein rakha hai.`,
      `बैकअप वापस आ गया: ${shop}${made}। पुराना डेटा भी बैकअप में रखा है।`,
      `Backup restored: ${shop}${made}. The earlier data is kept as a backup too.`
    );
  } else if (outcome === 'completed') {
    text = t(
      'Pichhli baar restore beech mein ruk gaya tha. Ab poora ho gaya hai.',
      'पिछली बार रीस्टोर बीच में रुक गया था। अब पूरा हो गया है।',
      'The last restore was interrupted. It is now complete.'
    );
  } else {
    text = t(
      'Pichhli baar restore poora nahi hua. Dukaan ka data pehle jaisa hi hai.',
      'पिछली बार रीस्टोर पूरा नहीं हुआ। दुकान का डेटा पहले जैसा ही है।',
      'The last restore did not finish. Your shop data is as it was before.'
    );
  }
  const close = () => {
    sessionStorage.removeItem(RESTORED_NOTE);
    localStorage.setItem(SEEN, mark);
    setNote(null);
    setSeen(mark);
  };
  return (
    <div className="mb-3" data-testid="restored-notice">
      <Notice kind={note || outcome === 'completed' ? 'good' : 'warning'}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>{text}</span>
          <Button onClick={close}>{t('Theek hai', 'ठीक है', 'OK')}</Button>
        </div>
      </Notice>
    </div>
  );
}
