import { type FormEvent, useEffect, useState } from 'react';
import { useApi, useAsistent } from '../../hooks/useApi';
import type { useObsidianSync } from '../../hooks/useObsidianSync';
import { localeFor, sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { PackPicker } from '../../screens/packs/PackPicker';
import { Button, Card, Input, Notice, pick } from '../../ui/kit';
import { type CapabilitiesSnapshot, SetupAssistant } from '../SetupAssistant';

interface SettingsScreenProps {
  obsidian: ReturnType<typeof useObsidianSync>;
  uiLang: UILanguage;
  onLang: (lang: UILanguage) => void;
  onChangePin: () => void;
  submissionMode: boolean;
  localMode: boolean;
  onLocalMode: (enabled: boolean) => void;
  onCapabilitiesUpdated: (caps: CapabilitiesSnapshot) => void;
  onAiConfigUpdated: () => void;
}

export function SettingsScreen({
  obsidian,
  uiLang,
  onLang,
  onChangePin,
  submissionMode,
  localMode,
  onLocalMode,
  onCapabilitiesUpdated,
  onAiConfigUpdated,
}: SettingsScreenProps) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <ShopName uiLang={uiLang} />
        <Backup uiLang={uiLang} />
      </div>
      {obsidian.available && <Obsidian uiLang={uiLang} sync={obsidian} />}
      <PackPicker uiLang={uiLang} />
      <Card title={pick(uiLang, 'Maalik ka PIN', 'मालिक का PIN', 'Owner PIN')}>
        <p className="mb-3">
          {pick(
            uiLang,
            'Is PIN ke bina staff munafa, kharid daam aur settings nahi khol sakta.',
            'इस PIN के बिना स्टाफ़ मुनाफ़ा, खरीद दाम और सेटिंग नहीं खोल सकता।',
            'Without this PIN, staff cannot view profit, purchase costs, or settings.'
          )}
        </p>
        <Button data-sarthi-id="settings.pin" onClick={onChangePin}>
          {pick(uiLang, 'PIN banayein ya badlein', 'PIN बनाएँ या बदलें', 'Set or change PIN')}
        </Button>
      </Card>
      <SetupAssistant
        uiLang={uiLang}
        submissionMode={submissionMode}
        onCapabilitiesUpdated={onCapabilitiesUpdated}
        onLanguageChange={onLang}
        onAiConfigUpdated={onAiConfigUpdated}
      />
      <Card
        title={pick(uiLang, 'Aapka data isi computer par hai', 'आपका डेटा इसी कंप्यूटर पर है', 'Your data stays on this computer')}
        action={
          !submissionMode && (
            <Button
              data-agent-id="settings-local-mode"
              data-sarthi-id="settings.local_mode"
              aria-pressed={localMode}
              tone={localMode ? 'primary' : 'secondary'}
              onClick={() => onLocalMode(!localMode)}
            >
              {localMode
                ? pick(uiLang, 'Internet band hai', 'इंटरनेट बंद है', 'Offline mode on')
                : pick(uiLang, 'Internet chalu hai', 'इंटरनेट चालू है', 'Online mode on')}
            </Button>
          )
        }
      >
        <p>
          {submissionMode || localMode
            ? pick(
                uiLang,
                'Bill, khata aur awaaz, sab bina internet ke chalta hai. Kuch bhi bahar nahi jaata.',
                'बिल, खाता और आवाज़, सब बिना इंटरनेट के चलता है। कुछ भी बाहर नहीं जाता।',
                'Billing, Customer Credit, and voice all work offline. Nothing leaves this computer.'
              )
            : pick(
                uiLang,
                'Internet chalu hai, isliye Sarthi ke sawaal bahar ki seva tak ja sakte hain.',
                'इंटरनेट चालू है, इसलिए सारथी के सवाल बाहर की सेवा तक जा सकते हैं।',
                'Online mode is on, so Sarthi questions may be sent to an external service.'
              )}
        </p>
        <Skills uiLang={uiLang} />
      </Card>
    </div>
  );
}

interface ShopProfile {
  shop_name: string;
  address: string;
  phone: string;
  gstin: string;
}

function ShopName({ uiLang }: { uiLang: UILanguage }) {
  const { request } = useApi();
  const [profile, setProfile] = useState<ShopProfile | null>(null);
  const [status, setStatus] = useState<{ kind: 'good' | 'error'; text: string } | null>(null);
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);

  useEffect(() => {
    request<ShopProfile>('get', '/api/shop/profile')
      .then(setProfile)
      .catch((e) => setStatus({ kind: 'error', text: sanitizeUiError(e, uiLang) }));
  }, []);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!profile) return;
    const { shop_name, address, phone, gstin } = profile;
    try {
      await request('post', '/api/shop/profile', { shop_name, address, phone, gstin });
      setStatus({ kind: 'good', text: t('Save ho gaya. Agle bill par yahi chhapega.', 'सेव हो गया। अगले बिल पर यही छपेगा।', 'Saved. This will print on the next bill.') });
    } catch (err) {
      setStatus({ kind: 'error', text: sanitizeUiError(err, uiLang) });
    }
  };

  const field = (key: keyof ShopProfile, label: string, required = false) =>
    profile && (
      <Input
        label={label}
        data-sarthi-id={`settings.shop.${key}`}
        maxLength={200}
        required={required}
        value={profile[key]}
        onChange={(e) => setProfile({ ...profile, [key]: e.target.value })}
      />
    );

  return (
    <Card title={t('Bill par kya chhape', 'बिल पर क्या छपे', 'Printed bill details')}>
      {profile && (
        <form className="space-y-3" onSubmit={(e) => void save(e)}>
          {field('shop_name', t('Dukaan ka naam', 'दुकान का नाम', 'Shop name'), true)}
          {field('address', t('Pata', 'पता', 'Address'))}
          <div className="grid gap-3 sm:grid-cols-2">
            {field('phone', t('Phone', 'फ़ोन', 'Phone'))}
            {field('gstin', t('GST number (agar ho)', 'GST नंबर (अगर हो)', 'GST number (if any)'))}
          </div>
          <Button type="submit" tone="primary" data-sarthi-id="settings.shop.save">
            {t('Save karo', 'सेव करो', 'Save')}
          </Button>
        </form>
      )}
      {status && (
        <div className="mt-3">
          <Notice kind={status.kind}>{status.text}</Notice>
        </div>
      )}
    </Card>
  );
}

function Obsidian({ uiLang, sync }: { uiLang: UILanguage; sync: SettingsScreenProps['obsidian'] }) {
  const { request } = useApi();
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ kind: 'good' | 'error'; text: string } | null>(null);
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const save = async () => {
    setBusy(true);
    setStatus(null);
    try {
      const summary = await request('get', '/api/obsidian/daily');
      const name = await window.dukaanAPI!.exportDailyNote(summary);
      if (name) setStatus({ kind: 'good', text: t('Note ban gaya — ', 'नोट बन गया — ', 'Note created — ') + name });
    } catch {
      setStatus({ kind: 'error', text: t('Owner login aur folder permission check karein.', 'मालिक का लॉगिन और फ़ोल्डर की अनुमति जाँचें।', 'Check owner login and folder permissions.') });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={t('Obsidian · Aaj ki report', 'Obsidian · आज की रिपोर्ट', "Obsidian · Today's report")}>
      <p className="mb-3">{t(
        'Apne vault mein bills ki ginti, bikri, galla aur udhaar ka naya note banayein. Customer ke naam nahi jaayenge. Synced vault mein report share ho sakti hai.',
        'अपने वॉल्ट में बिलों की गिनती, बिक्री, गल्ला और उधार का नया नोट बनाएँ। ग्राहक के नाम नहीं जाएँगे। सिंक वाले वॉल्ट में रिपोर्ट साझा हो सकती है।',
        'Create a note in your vault with bill count, sales, drawer cash, and dues. Customer names are excluded. Synced vaults may share this report.'
      )}</p>
      <p className="mb-3 text-sm">
        {t('Owner mode mein har 30 second mein totals check honge. Apni baatein “Shop notes” mein likhein.',
          'मालिक मोड में हर 30 सेकंड में हिसाब जाँचा जाएगा। अपनी बातें “Shop notes” में लिखें।',
          'In Owner mode totals are checked every 30 seconds. Write your own notes under “Shop notes”.')}
      </p>
      {sync.status?.folder && (
        <div className="mb-3 break-all rounded-lg bg-slate-100 p-3 dark:bg-slate-800">
          <strong>Auto-sync · {t('Chalu', 'चालू', 'On')}</strong>
          <p className="text-sm">{sync.status.folder}</p>
          {sync.status.checked && <p className="text-sm">
            {t('Aakhri jaanch', 'आखिरी जाँच', 'Last checked')} · {new Date(sync.status.checked).toLocaleTimeString('en-IN')}
          </p>}
        </div>
      )}
      {sync.status?.error && <Notice kind="error">
        {sync.status.error === 'conflict'
          ? t('Live note badla hua hai. Use rename karein, phir sync karein. Purana note surakshit hai.',
            'लाइव नोट बदला हुआ है। उसका नाम बदलें और फिर सिंक करें। पुराना नोट सुरक्षित है।',
            'The live note was modified. Rename it and sync again. Your old note is safe.')
          : t('Sync nahi hua. Folder aur owner login check karein.', 'सिंक नहीं हुआ। फ़ोल्डर और मालिक का लॉगिन जाँचें।', 'Sync failed. Check the folder and owner login.')}
      </Notice>}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button tone="primary" data-testid="obsidian-enable" disabled={busy || sync.busy} onClick={() => void sync.run('enable')}>
          {sync.status?.folder
            ? t('Vault badlein', 'वॉल्ट बदलें', 'Change vault')
            : t('Vault chunein aur auto-sync chalu karein', 'वॉल्ट चुनें और ऑटो-सिंक चालू करें', 'Choose vault and turn on auto-sync')}
        </Button>
        {sync.status?.folder && <>
          <Button disabled={busy || sync.busy} onClick={() => void sync.run('sync')}>{t('Abhi sync karein', 'अभी सिंक करें', 'Sync now')}</Button>
          <Button data-testid="obsidian-disable" disabled={busy || sync.busy} onClick={() => void sync.run('disable')}>
            {t('Auto-sync band karein', 'ऑटो-सिंक बंद करें', 'Turn off auto-sync')}
          </Button>
        </>}
        <Button disabled={busy || sync.busy} onClick={() => void save()}>
          {t('Ek baar export karein', 'एक बार एक्सपोर्ट करें', 'Export once')}
        </Button>
      </div>
      {status && <Notice kind={status.kind}>{status.text}</Notice>}
    </Card>
  );
}

function Backup({ uiLang }: { uiLang: UILanguage }) {
  const { request } = useApi();
  const [last, setLast] = useState<number | null>(null);
  const [working, setWorking] = useState(false);
  const [status, setStatus] = useState<{ kind: 'good' | 'error'; text: string } | null>(null);
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);

  const refresh = () =>
    request<{ backups: Array<{ modified: number }> }>('get', '/api/backups').then((r) => setLast(r.backups[0]?.modified ?? null));

  useEffect(() => {
    refresh().catch((e) => setStatus({ kind: 'error', text: sanitizeUiError(e, uiLang) }));
  }, []);

  const backUp = async () => {
    setWorking(true);
    try {
      const r = await request<{ backed_up: boolean }>('post', '/api/backup');
      if (!r.backed_up) throw new Error(t('Backup nahi ban paaya.', 'बैकअप नहीं बन पाया।', 'Could not create backup.'));
      await refresh();
      setStatus({ kind: 'good', text: t('Backup ho gaya.', 'बैकअप हो गया।', 'Backup complete.') });
    } catch (e) {
      setStatus({ kind: 'error', text: sanitizeUiError(e, uiLang) });
    } finally {
      setWorking(false);
    }
  };

  const when =
    last && new Date(last * 1000).toLocaleString(localeFor(uiLang), { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
  return (
    <Card title={t('Data ka backup', 'डेटा का बैकअप', 'Data backup')}>
      <p className="mb-3">
        {when
          ? t(`Aakhri backup: ${when}`, `आखिरी बैकअप: ${when}`, `Last backup: ${when}`)
          : t('Abhi tak koi backup nahi hai.', 'अभी तक कोई बैकअप नहीं है।', 'No backup yet.')}
      </p>
      <Button tone="primary" data-sarthi-id="settings.backup" disabled={working} onClick={() => void backUp()}>
        {working ? t('Backup ho raha hai…', 'बैकअप हो रहा है…', 'Backing up…') : t('Abhi backup lo', 'अभी बैकअप लो', 'Back up now')}
      </Button>
      <p className="mt-3 text-sm text-slate-600 dark:text-slate-400">
        {t(
          'Backup isi computer par banta hai. Computer kharab hone se bachne ke liye use pen drive par bhi rakhein.',
          'बैकअप इसी कंप्यूटर पर बनता है। कंप्यूटर ख़राब होने से बचने के लिए उसे पेन ड्राइव पर भी रखें।',
          'Backups are saved on this computer. Also keep a copy on a USB drive in case this computer fails.'
        )}
      </p>
      {status && (
        <div className="mt-3">
          <Notice kind={status.kind}>{status.text}</Notice>
        </div>
      )}
    </Card>
  );
}

function Skills({ uiLang }: { uiLang: UILanguage }) {
  const { listSkills } = useAsistent();
  const [skills, setSkills] = useState<Array<{ name: string; description: string }> | null>(null);
  return (
    <details
      className="mt-3"
      onToggle={() => {
        if (!skills) listSkills().then((r) => setSkills(r.skills)).catch(() => undefined);
      }}
    >
      <summary className="flex min-h-[44px] cursor-pointer items-center">
        {pick(uiLang, 'Technical jaankari', 'तकनीकी जानकारी', 'Technical details')}
      </summary>
      <ul className="space-y-2 text-sm">
        {skills?.map((s) => (
          <li key={s.name}>
            <span className="font-mono font-semibold">{s.name}</span>: {s.description}
          </li>
        ))}
      </ul>
    </details>
  );
}
