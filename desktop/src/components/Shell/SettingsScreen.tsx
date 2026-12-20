import { type FormEvent, useEffect, useState } from 'react';
import { useApi, useAsistent } from '../../hooks/useApi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { PackPicker } from '../../screens/packs/PackPicker';
import { Button, Card, Input, Notice, pick } from '../../ui/kit';
import { type CapabilitiesSnapshot, SetupAssistant } from '../SetupAssistant';

interface SettingsScreenProps {
  uiLang: UILanguage;
  onChangePin: () => void;
  submissionMode: boolean;
  localMode: boolean;
  onLocalMode: (enabled: boolean) => void;
  onCapabilitiesUpdated: (caps: CapabilitiesSnapshot) => void;
  onAiConfigUpdated: () => void;
}

export function SettingsScreen({
  uiLang,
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
      <PackPicker uiLang={uiLang} />
      <Card title={pick(uiLang, 'Maalik ka PIN', 'मालिक का PIN')}>
        <p className="mb-3">
          {pick(
            uiLang,
            'Is PIN ke bina staff munafa, kharid daam aur settings nahi khol sakta.',
            'इस PIN के बिना स्टाफ़ मुनाफ़ा, खरीद दाम और सेटिंग नहीं खोल सकता।'
          )}
        </p>
        <Button data-sarthi-id="settings.pin" onClick={onChangePin}>
          {pick(uiLang, 'PIN banayein ya badlein', 'PIN बनाएँ या बदलें')}
        </Button>
      </Card>
      <SetupAssistant
        submissionMode={submissionMode}
        onCapabilitiesUpdated={onCapabilitiesUpdated}
        onAiConfigUpdated={onAiConfigUpdated}
      />
      <Card
        title={pick(uiLang, 'Aapka data isi computer par hai', 'आपका डेटा इसी कंप्यूटर पर है')}
        action={
          !submissionMode && (
            <Button
              data-agent-id="settings-local-mode"
              data-sarthi-id="settings.local_mode"
              aria-pressed={localMode}
              tone={localMode ? 'primary' : 'secondary'}
              onClick={() => onLocalMode(!localMode)}
            >
              {localMode ? pick(uiLang, 'Internet band hai', 'इंटरनेट बंद है') : pick(uiLang, 'Internet chalu hai', 'इंटरनेट चालू है')}
            </Button>
          )
        }
      >
        <p>
          {submissionMode || localMode
            ? pick(
                uiLang,
                'Bill, khata aur awaaz, sab bina internet ke chalta hai. Kuch bhi bahar nahi jaata.',
                'बिल, खाता और आवाज़, सब बिना इंटरनेट के चलता है। कुछ भी बाहर नहीं जाता।'
              )
            : pick(
                uiLang,
                'Internet chalu hai, isliye Sarthi ke sawaal bahar ki seva tak ja sakte hain.',
                'इंटरनेट चालू है, इसलिए सारथी के सवाल बाहर की सेवा तक जा सकते हैं।'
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
  const t = (hinglish: string, hi: string) => pick(uiLang, hinglish, hi);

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
      setStatus({ kind: 'good', text: t('Save ho gaya. Agle bill par yahi chhapega.', 'सेव हो गया। अगले बिल पर यही छपेगा।') });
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
    <Card title={t('Bill par kya chhape', 'बिल पर क्या छपे')}>
      {profile && (
        <form className="space-y-3" onSubmit={(e) => void save(e)}>
          {field('shop_name', t('Dukaan ka naam', 'दुकान का नाम'), true)}
          {field('address', t('Pata', 'पता'))}
          <div className="grid gap-3 sm:grid-cols-2">
            {field('phone', t('Phone', 'फ़ोन'))}
            {field('gstin', t('GST number (agar ho)', 'GST नंबर (अगर हो)'))}
          </div>
          <Button type="submit" tone="primary" data-sarthi-id="settings.shop.save">
            {t('Save karo', 'सेव करो')}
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

function Backup({ uiLang }: { uiLang: UILanguage }) {
  const { request } = useApi();
  const [last, setLast] = useState<number | null>(null);
  const [working, setWorking] = useState(false);
  const [status, setStatus] = useState<{ kind: 'good' | 'error'; text: string } | null>(null);
  const t = (hinglish: string, hi: string) => pick(uiLang, hinglish, hi);

  const refresh = () =>
    request<{ backups: Array<{ modified: number }> }>('get', '/api/backups').then((r) => setLast(r.backups[0]?.modified ?? null));

  useEffect(() => {
    refresh().catch((e) => setStatus({ kind: 'error', text: sanitizeUiError(e, uiLang) }));
  }, []);

  const backUp = async () => {
    setWorking(true);
    try {
      const r = await request<{ backed_up: boolean }>('post', '/api/backup');
      if (!r.backed_up) throw new Error(t('Backup nahi ban paaya.', 'बैकअप नहीं बन पाया।'));
      await refresh();
      setStatus({ kind: 'good', text: t('Backup ho gaya.', 'बैकअप हो गया।') });
    } catch (e) {
      setStatus({ kind: 'error', text: sanitizeUiError(e, uiLang) });
    } finally {
      setWorking(false);
    }
  };

  const when =
    last && new Date(last * 1000).toLocaleString(uiLang === 'hi' ? 'hi-IN' : 'en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
  return (
    <Card title={t('Data ka backup', 'डेटा का बैकअप')}>
      <p className="mb-3">
        {when
          ? t(`Aakhri backup: ${when}`, `आखिरी बैकअप: ${when}`)
          : t('Abhi tak koi backup nahi hai.', 'अभी तक कोई बैकअप नहीं है।')}
      </p>
      <Button tone="primary" data-sarthi-id="settings.backup" disabled={working} onClick={() => void backUp()}>
        {working ? t('Backup ho raha hai…', 'बैकअप हो रहा है…') : t('Abhi backup lo', 'अभी बैकअप लो')}
      </Button>
      <p className="mt-3 text-sm text-slate-600 dark:text-slate-400">
        {t(
          'Backup isi computer par banta hai. Computer kharab hone se bachne ke liye use pen drive par bhi rakhein.',
          'बैकअप इसी कंप्यूटर पर बनता है। कंप्यूटर ख़राब होने से बचने के लिए उसे पेन ड्राइव पर भी रखें।'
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
        {pick(uiLang, 'Technical jaankari', 'तकनीकी जानकारी')}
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
