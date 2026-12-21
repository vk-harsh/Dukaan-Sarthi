import { type FormEvent, type ReactNode, useEffect, useState } from 'react';
import { clearDrafts, setShopScope, shopScope, unsavedWork } from '../../hooks/shopDrafts';
import { clearPendingSaves, rolesWithOpenSaves } from '../../hooks/usePendingSaves';
import { useApi, useHealth } from '../../hooks/useApi';
import { localeFor, sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Dialog } from '../../screens/bill/Dialog';
import { Badge, Button, Input, Notice, pick, plural } from '../../ui/kit';
import { PinDialog } from './PinDialog';
import { RESTORED_NOTE } from './RestoredNotice';

interface Counts {
  bills: number;
  products: number;
  customers: number;
}
interface ShopRecords {
  shop_name: string | null;
  last_bill_date: string | null;
  counts: Counts;
}
interface BackupSet extends ShopRecords {
  filename: string;
  modified: number;
  kind: 'manual' | 'before_restore';
}
interface BackupList {
  folder: string;
  backups: BackupSet[];
  skipped: Array<{ filename: string; reason: string }>;
}
interface Preview extends ShopRecords {
  filename: string;
  set_id: string;
  created_at: number;
  same_shop: boolean | null;
  current: ShopRecords;
}

type Say = (hinglish: string, hi: string, en: string) => string;

/** The server answers with a code first, so the owner reads the reason in their own language. */
function reasonText(raw: string, t: Say, uiLang: UILanguage): string {
  const wait = /locked.*?(\d+)s/.exec(raw);
  if (wait) return t(`Bahut baar galat PIN. ${wait[1]} second baad koshish karein.`, `बहुत बार गलत PIN। ${wait[1]} सेकंड बाद कोशिश करें।`, `Too many wrong PINs. Try again in ${wait[1]} seconds.`);
  if (/Invalid owner PIN/.test(raw)) return t('PIN galat hai. Kuch nahi badla.', 'PIN गलत है। कुछ नहीं बदला।', 'Incorrect PIN. Nothing was changed.');
  switch (/^([A-Z_]+):/.exec(raw)?.[1]) {
    case 'NOT_FOUND':
    case 'INCOMPLETE':
      return t('Is backup ki koi file nahi mili. Teeno file dobara copy karein.', 'इस बैकअप की कोई फ़ाइल नहीं मिली। तीनों फ़ाइलें दोबारा कॉपी करें।', 'A file of this backup is missing. Copy all three files again.');
    case 'DAMAGED':
      return t('Yeh backup kharab hai, isliye istemal nahi hoga. Doosra backup chunein.', 'यह बैकअप ख़राब है, इसलिए इस्तेमाल नहीं होगा। दूसरा बैकअप चुनें।', 'This backup is damaged and cannot be used. Choose another one.');
    case 'CHANGED':
      return t('Backup ki file badal gayi hai. Dobara dekhein.', 'बैकअप की फ़ाइल बदल गई है। दोबारा देखें।', 'The backup files have changed. Open the preview again.');
    case 'NEWER_APP':
      return t('Yeh backup naye app ka hai. Pehle app update karein.', 'यह बैकअप नए ऐप का है। पहले ऐप अपडेट करें।', 'This backup is from a newer version of the app. Update the app first.');
    case 'NO_SPACE':
      return t('Disk mein jagah kam hai. Jagah khaali karke dobara karein.', 'डिस्क में जगह कम है। जगह खाली करके दोबारा करें।', 'There is not enough free disk space. Free some space and try again.');
    case 'BUSY':
      return t('Abhi doosra kaam save ho raha hai. Thodi der mein dobara karein.', 'अभी दूसरा काम सेव हो रहा है। थोड़ी देर में दोबारा करें।', 'Other work is still being saved. Try again in a moment.');
    case 'ROLLED_BACK':
      return t('Restore poora nahi hua. Dukaan ka data pehle jaisa hi hai.', 'रीस्टोर पूरा नहीं हुआ। दुकान का डेटा पहले जैसा ही है।', 'The restore did not finish. Your shop data is as it was before.');
    case 'UNSAFE':
      return t('Restore ruk gaya. App band karke phir kholein. Koi file delete na karein.', 'रीस्टोर रुक गया। ऐप बंद करके फिर खोलें। कोई फ़ाइल न मिटाएँ।', 'The restore stopped. Close the app and open it again. Do not delete any file.');
    default:
      return sanitizeUiError(raw, uiLang);
  }
}

export function RestoreBackup({ uiLang, onClose }: { uiLang: UILanguage; onClose: () => void }) {
  const t: Say = (hinglish, hi, en) => pick(uiLang, hinglish, hi, en);
  const { request } = useApi();
  const { checkHealth } = useHealth();
  const [list, setList] = useState<BackupList | null>(null);
  const [chosen, setChosen] = useState<Preview | null>(null);
  const [pinIsSet, setPinIsSet] = useState(true);
  const [makingPin, setMakingPin] = useState(false);
  const [pin, setPin] = useState('');
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState<'reading' | 'restoring' | null>(null);
  const [error, setError] = useState('');

  const when = (seconds: number) =>
    new Date(seconds * 1000).toLocaleString(localeFor(uiLang), { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
  const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(localeFor(uiLang), { day: 'numeric', month: 'short', year: 'numeric' });
  const shopName = (r: ShopRecords) => r.shop_name ?? t('Dukaan ka naam is backup mein nahi hai', 'दुकान का नाम इस बैकअप में नहीं है', 'This backup does not contain a shop name');
  const contents = (r: ShopRecords) => {
    const { bills, products, customers } = r.counts;
    const last = r.last_bill_date ? t(` · aakhri bill ${day(r.last_bill_date)}`, ` · आखिरी बिल ${day(r.last_bill_date)}`, ` · last bill ${day(r.last_bill_date)}`) : '';
    return t(`${bills} bill, ${products} maal, ${customers} grahak${last}`, `${bills} बिल, ${products} माल, ${customers} ग्राहक${last}`, `${plural(bills, 'bill')}, ${plural(products, 'product')}, ${plural(customers, 'customer')}${last}`);
  };
  const fail = (e: unknown) => setError(reasonText(e instanceof Error ? e.message : String(e), t, uiLang));

  const load = () => {
    setError('');
    setBusy('reading');
    Promise.all([request<BackupList>('get', '/api/backups'), request<{ pin_is_set: boolean }>('get', '/api/auth/role')])
      .then(([found, auth]) => {
        setList(found);
        setPinIsSet(auth.pin_is_set);
      })
      .catch(fail)
      .finally(() => setBusy(null));
  };
  useEffect(load, []);

  const preview = async (filename: string) => {
    setError('');
    setBusy('reading');
    try {
      setChosen(await request<Preview>('get', `/api/backups/preview?filename=${encodeURIComponent(filename)}`, undefined, 0));
      setPin('');
      setAgreed(false);
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  };

  /** Everything this window remembers is about the old records, so it starts again from the restored ones. */
  const startAgain = (set: Preview) => {
    clearDrafts();
    clearPendingSaves();
    sessionStorage.setItem(RESTORED_NOTE, JSON.stringify({ shop: set.shop_name, made: set.created_at }));
    window.location.reload();
  };

  const restore = async (e: FormEvent) => {
    e.preventDefault();
    if (!chosen || busy) return;
    if (!agreed) return setError(t('Pehle neeche tick karein.', 'पहले नीचे टिक करें।', 'Tick the box first.'));
    if (!/^\d{4,6}$/.test(pin)) return setError(t('Maalik ka PIN daalein.', 'मालिक का PIN डालें।', 'Enter the owner PIN.'));
    setError('');
    setBusy('restoring');
    const before = shopScope();
    try {
      await request('post', '/api/restore', { filename: chosen.filename, set_id: chosen.set_id, pin, confirmed: true }, 0);
      startAgain(chosen);
    } catch (err) {
      setPin('');
      if (typeof (err as { status?: number }).status !== 'number') {
        // The answer was lost. The records themselves say whether the restore happened.
        const now = await checkHealth().catch(() => null);
        if (now?.shop_scope && now.shop_scope !== before) {
          setShopScope(now.shop_scope);
          return startAgain(chosen);
        }
      }
      fail(err);
      setBusy(null);
    }
  };

  if (makingPin) {
    return (
      <PinDialog
        purpose="create"
        uiLang={uiLang}
        onClose={() => setMakingPin(false)}
        onDone={() => {
          setMakingPin(false);
          setPinIsSet(true);
        }}
      />
    );
  }

  const title = t('Backup wapas laayein', 'बैकअप वापस लाएँ', 'Restore a backup');
  const cancel = (
    <Button data-testid="restore-cancel" disabled={busy === 'restoring'} onClick={onClose}>
      {t('Rehne dein', 'रहने दें', 'Cancel')}
    </Button>
  );
  const problem = error && <Notice kind="error">{error}</Notice>;
  // While the databases are being replaced, Escape must not hide what is going on.
  const shell = (children: ReactNode) => (
    <div
      onKeyDownCapture={(e) => {
        if (e.key === 'Escape' && busy === 'restoring') e.preventDefault();
      }}
    >
      <Dialog title={title} wide onClose={onClose}>
        <div data-testid="restore-dialog" className="space-y-3">{children}</div>
      </Dialog>
    </div>
  );

  const unanswered = rolesWithOpenSaves();
  if (unanswered.size) {
    return shell(
      <>
        <Notice kind="warning">
          {t(
            'Ek entry ka save pakka nahi hua. Upar di gayi entry ka "Record check karein" dabayein, phir yahan aayein.',
            'एक एंट्री का सेव पक्का नहीं हुआ। ऊपर दी गई एंट्री का "रिकॉर्ड जाँचें" दबाएँ, फिर यहाँ आएँ।',
            'One entry may not have been saved. Use "Check records" on the notice at the top, then come back here.'
          )}
          {!unanswered.has('owner') && ` ${t('Yeh entry staff ne ki thi, isliye pehle Staff par jayein.', 'यह एंट्री स्टाफ़ ने की थी, इसलिए पहले स्टाफ़ पर जाएँ।', 'It was made by staff, so switch to Staff first.')}`}
        </Notice>
        <div className="flex justify-end">{cancel}</div>
      </>
    );
  }

  if (chosen) {
    const lost = unsavedWork().map((w) => ({
      bill: t('adhoora bill', 'अधूरा बिल', 'an unfinished bill'),
      khata: t('adhoori khata entry', 'अधूरी खाता एंट्री', 'an unfinished credit entry'),
      purchase: t('adhoori kharid', 'अधूरी खरीद', 'an unfinished purchase'),
    })[w]);
    const row = (label: string, r: ShopRecords, extra?: string) => (
      <div className="rounded-lg border border-slate-300 p-3 dark:border-slate-600">
        <p className="text-sm text-slate-600 dark:text-slate-400">{label}</p>
        <p className="break-words font-semibold">{shopName(r)}</p>
        <p>{contents(r)}</p>
        {extra && <p className="text-sm text-slate-600 dark:text-slate-400">{extra}</p>}
      </div>
    );
    return shell(
      <form onSubmit={(e) => void restore(e)} noValidate className="space-y-3" data-testid="restore-preview">
        <div className="grid gap-3 sm:grid-cols-2">
          {row(t('Abhi ka data (hat jayega)', 'अभी का डेटा (हट जाएगा)', 'Data now (will be replaced)'), chosen.current)}
          {row(t('Is backup ka data (wapas aayega)', 'इस बैकअप का डेटा (वापस आएगा)', 'Data in this backup (will come back)'), chosen,
            t(`Backup: ${when(chosen.created_at)}`, `बैकअप: ${when(chosen.created_at)}`, `Backed up: ${when(chosen.created_at)}`))}
        </div>
        {chosen.same_shop === false && (
          <Notice kind="warning">
            {t('Yeh backup kisi doosri dukaan ya doosre computer ka hai.', 'यह बैकअप किसी दूसरी दुकान या दूसरे कंप्यूटर का है।', 'This backup is from a different shop or a different computer.')}
          </Notice>
        )}
        <Notice kind="warning">
          {t(
            'Is backup ke baad ke saare bill, udhaar aur maal ke badlav hat jayenge. Pehle abhi ke data ka ek alag backup apne aap banega.',
            'इस बैकअप के बाद के सारे बिल, उधार और माल के बदलाव हट जाएँगे। पहले अभी के डेटा का एक अलग बैकअप अपने आप बनेगा।',
            'All bills, credit and stock changes made after this backup will be removed. A separate backup of the current data is made first.'
          )}
          {lost.length > 0 && ` ${t(`Yeh bhi hatega: ${lost.join(', ')}.`, `यह भी हटेगा: ${lost.join(', ')}।`, `This will also be discarded: ${lost.join(', ')}.`)}`}
        </Notice>
        {pinIsSet ? (
          <fieldset disabled={busy !== null} className="space-y-3">
            <label className="flex min-h-[44px] items-center gap-3">
              <input type="checkbox" className="h-5 w-5 shrink-0" data-testid="restore-agree" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
              {t('Haan, abhi ka data is backup se badal dein', 'हाँ, अभी का डेटा इस बैकअप से बदल दें', 'Yes, replace the current data with this backup')}
            </label>
            <Input label={t('Maalik ka PIN', 'मालिक का PIN', 'Owner PIN')} type="password" inputMode="numeric" autoComplete="off" maxLength={6}
              data-testid="restore-pin" value={pin} onChange={(e) => setPin(e.target.value)} />
          </fieldset>
        ) : (
          <Notice kind="info">
            <div className="flex flex-wrap items-center justify-between gap-2">
              {t('Restore ke liye pehle maalik ka PIN banana hoga.', 'रीस्टोर के लिए पहले मालिक का PIN बनाना होगा।', 'Set an owner PIN before restoring.')}
              <Button data-testid="restore-make-pin" onClick={() => setMakingPin(true)}>{t('PIN banayein', 'PIN बनाएँ', 'Set PIN')}</Button>
            </div>
          </Notice>
        )}
        {problem}
        {busy === 'restoring' && (
          <p role="status">
            {t('Data wapas aa raha hai. App band na karein…', 'डेटा वापस आ रहा है। ऐप बंद न करें…', 'Restoring your data. Do not close the app…')}
          </p>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <Button className="mr-auto" data-testid="restore-back" disabled={busy === 'restoring'} onClick={() => { setChosen(null); load(); }}>
            {t('Doosra backup chunein', 'दूसरा बैकअप चुनें', 'Choose another backup')}
          </Button>
          {cancel}
          <Button type="submit" tone="danger" data-testid="restore-commit" disabled={busy !== null || !pinIsSet}>
            {busy === 'restoring' ? t('Ruk jaiye…', 'रुक जाइए…', 'Please wait…') : t('Data badal dein', 'डेटा बदल दें', 'Replace data')}
          </Button>
        </div>
      </form>
    );
  }

  return shell(
    <>
      <p>
        {t(
          'Koi backup chunein. Pehle aap dekhenge ki usme kya hai. Tab tak kuch nahi badlega.',
          'कोई बैकअप चुनें। पहले आप देखेंगे कि उसमें क्या है। तब तक कुछ नहीं बदलेगा।',
          'Choose a backup to see what is in it. Nothing changes until you confirm.'
        )}
      </p>
      {problem}
      {busy === 'reading' && <p role="status">{t('Dekh rahe hain…', 'देख रहे हैं…', 'Checking…')}</p>}
      {list?.backups.length === 0 && (
        <Notice kind="info">{t('Yahan koi poora backup nahi hai.', 'यहाँ कोई पूरा बैकअप नहीं है।', 'There is no complete backup here.')}</Notice>
      )}
      <ul className="max-h-[38vh] space-y-2 overflow-auto" data-testid="restore-list">
        {list?.backups.map((b) => (
          <li key={b.filename} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-300 p-3 dark:border-slate-600">
            <div className="min-w-0">
              <p className="font-semibold">
                {when(b.modified)}{' '}
                {b.kind === 'before_restore' && <Badge tone="neutral">{t('Restore se pehle ka', 'रीस्टोर से पहले का', 'Made before a restore')}</Badge>}
              </p>
              <p className="break-words">{shopName(b)}</p>
              <p className="text-sm text-slate-600 dark:text-slate-400">{contents(b)}</p>
            </div>
            <Button data-testid="restore-choose" disabled={busy !== null} onClick={() => void preview(b.filename)}
              aria-label={t(`${when(b.modified)} ka backup dekhein`, `${when(b.modified)} का बैकअप देखें`, `Look at the backup of ${when(b.modified)}`)}>
              {t('Dekhein', 'देखें', 'View')}
            </Button>
          </li>
        ))}
      </ul>
      {list && list.skipped.length > 0 && (
        <Notice kind="warning">
          <div data-testid="restore-skipped">
            {t('Yeh backup adhoore ya kharab hain, isliye nahi dikhaye:', 'ये बैकअप अधूरे या ख़राब हैं, इसलिए नहीं दिखाए:', 'These backups are incomplete or damaged, so they are not offered:')}{' '}
            <span className="break-all text-sm">{list.skipped.map((s) => s.filename.replace(/\.duckdb$/, '')).join(', ')}</span>
          </div>
        </Notice>
      )}
      <details>
        <summary className="flex min-h-[44px] cursor-pointer items-center">
          {t('Backup pen drive par hai?', 'बैकअप पेन ड्राइव पर है?', 'Is the backup on a USB drive?')}
        </summary>
        <p>
          {t(
            'Ek hi naam ki teeno file is folder mein copy karein: .duckdb, .sqlite aur .manifest.json. Phir list dobara dekhein.',
            'एक ही नाम की तीनों फ़ाइलें इस फ़ोल्डर में कॉपी करें: .duckdb, .sqlite और .manifest.json। फिर सूची दोबारा देखें।',
            'Copy the three files with the same name into this folder: .duckdb, .sqlite and .manifest.json. Then refresh the list.'
          )}
        </p>
        <p className="mt-1 select-all break-all font-mono text-sm">{list?.folder}</p>
      </details>
      <div className="flex flex-wrap justify-end gap-2">
        <Button className="mr-auto" data-testid="restore-refresh" disabled={busy !== null} onClick={load}>
          {t('List dobara dekhein', 'सूची दोबारा देखें', 'Refresh list')}
        </Button>
        {cancel}
      </div>
    </>
  );
}
