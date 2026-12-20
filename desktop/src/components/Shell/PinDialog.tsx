import { type FormEvent, useState } from 'react';
import { useApi } from '../../hooks/useApi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Dialog } from '../../screens/bill/Dialog';
import { Button, Input, Notice, pick } from '../../ui/kit';

export interface RoleSession {
  role: 'owner' | 'staff';
  session_id?: string;
}

/** create: before the first staff use. change: from settings. enter: staff back to owner. */
export type PinPurpose = 'create' | 'change' | 'enter';

interface Props {
  purpose: PinPurpose;
  uiLang: UILanguage;
  /** A session comes only when the dialog itself made the person owner. */
  onDone: (session?: RoleSession) => void;
  onClose: () => void;
}

const isPin = (text: string) => /^\d{4,6}$/.test(text);
const isEasy = (pin: string) => new Set(pin).size === 1 || '0123456789'.includes(pin);

export function PinDialog({ purpose, uiLang, onDone, onClose }: Props) {
  const t = (hinglish: string, hi: string) => pick(uiLang, hinglish, hi);
  const { request } = useApi();
  const [forgot, setForgot] = useState(false);
  const [old, setOld] = useState(''); // current PIN or recovery code
  const [pin, setPin] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [made, setMade] = useState<{ code: string; session?: RoleSession } | null>(null);

  const makesPin = purpose !== 'enter' || forgot;

  const errorText = (e: unknown) => {
    const raw = e instanceof Error ? e.message : String(e);
    const wait = /locked.*?(\d+)s/.exec(raw);
    if (wait) return t(`Bahut baar galat daala. ${wait[1]} second baad koshish karein.`, `बहुत बार गलत डाला। ${wait[1]} सेकंड बाद कोशिश करें।`);
    if (/Invalid owner PIN/.test(raw)) return t('PIN galat hai.', 'PIN गलत है।');
    if (/Invalid recovery code/.test(raw)) return t('Code galat hai.', 'कोड गलत है।');
    return sanitizeUiError(raw, uiLang);
  };

  const problem = () => {
    if (!makesPin) return isPin(pin) ? '' : t('4 se 6 number ka PIN daalein.', '4 से 6 नंबर का PIN डालें।');
    if (!isPin(pin)) return t('Naya PIN 4 se 6 number ka rakhein.', 'नया PIN 4 से 6 नंबर का रखें।');
    if (isEasy(pin)) return t('Yeh PIN koi bhi pehchaan lega. Doosra rakhein.', 'यह PIN कोई भी पहचान लेगा। दूसरा रखें।');
    if (pin !== again) return t('Dono baar PIN alag hai.', 'दोनों बार PIN अलग है।');
    return '';
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const wrong = problem();
    setError(wrong);
    if (wrong) return;
    setSaving(true);
    try {
      if (!makesPin) {
        onDone(await request<RoleSession>('post', '/api/auth/role', { role: 'owner', pin }));
        return;
      }
      if (forgot) {
        const url = '/api/auth/pin/reset';
        const session = await request<RoleSession & { recovery_code: string }>('post', url, { pin, recovery_code: old });
        setMade({ code: session.recovery_code, session });
      } else {
        const { recovery_code } = await request<{ recovery_code: string }>('post', '/api/auth/pin', { pin, current_pin: old });
        setMade({ code: recovery_code });
      }
    } catch (err) {
      setError(errorText(err));
      setPin('');
      setAgain('');
    } finally {
      setSaving(false);
    }
  };

  if (made) {
    // The PIN is already saved, so closing with Escape also counts as done.
    const done = () => onDone(made.session);
    return (
      <Dialog title={t('Yeh code kaagaz par likh lein', 'यह कोड कागज़ पर लिख लें')} onClose={done}>
        <p>
          {t(
            'PIN bhool gaye to sirf isi code se khulega. Yeh dobara nahi dikhega, aur staff ko na dikhayein.',
            'PIN भूल गए तो सिर्फ़ इसी कोड से खुलेगा। यह दोबारा नहीं दिखेगा, और स्टाफ़ को न दिखाएँ।'
          )}
        </p>
        <p data-sarthi-id="pin.recovery" className="my-4 text-center text-3xl font-bold tracking-widest tabular-nums">
          {made.code}
        </p>
        <Button tone="primary" autoFocus className="w-full" data-sarthi-id="pin.noted" onClick={done}>
          {t('Likh liya', 'लिख लिया')}
        </Button>
      </Dialog>
    );
  }

  const field = (id: string, label: string, value: string, set: (text: string) => void, isCode = false) => (
    <Input
      label={label}
      type={isCode ? 'text' : 'password'}
      inputMode="numeric"
      autoComplete="off"
      maxLength={isCode ? 12 : 6}
      data-sarthi-id={id}
      value={value}
      onChange={(e) => set(e.target.value)}
    />
  );
  const title =
    purpose === 'create'
      ? t('Pehle maalik ka PIN banayein', 'पहले मालिक का PIN बनाएँ')
      : purpose === 'change'
        ? t('Maalik ka PIN badlein', 'मालिक का PIN बदलें')
        : forgot
          ? t('Code se naya PIN banayein', 'कोड से नया PIN बनाएँ')
          : t('Maalik ka PIN daalein', 'मालिक का PIN डालें');

  return (
    <Dialog title={title} onClose={onClose}>
      <form key={String(forgot)} onSubmit={(e) => void save(e)} noValidate className="space-y-3">
        {purpose === 'create' && (
          <p>
            {t(
              'Staff ko munafa aur kharid daam nahi dikhega. Wapas maalik banne ke liye yahi PIN lagega.',
              'स्टाफ़ को मुनाफ़ा और खरीद दाम नहीं दिखेगा। वापस मालिक बनने के लिए यही PIN लगेगा।'
            )}
          </p>
        )}
        {purpose === 'change' && field('pin.current', t('Abhi ka PIN', 'अभी का PIN'), old, setOld)}
        {forgot && field('pin.code', t('Kaagaz par likha code', 'कागज़ पर लिखा कोड'), old, setOld, true)}
        {field('pin.value', makesPin ? t('Naya PIN (4 se 6 number)', 'नया PIN (4 से 6 नंबर)') : 'PIN', pin, setPin)}
        {makesPin && field('pin.again', t('Wahi PIN phir se', 'वही PIN फिर से'), again, setAgain)}
        {error && <Notice kind="error">{error}</Notice>}
        <div className="flex flex-wrap justify-end gap-2">
          {purpose === 'enter' && !forgot && (
            <Button
              className="mr-auto"
              data-sarthi-id="pin.forgot"
              onClick={() => {
                setForgot(true);
                setPin('');
                setError('');
              }}
            >
              {t('PIN bhool gaye?', 'PIN भूल गए?')}
            </Button>
          )}
          <Button data-sarthi-id="pin.close" onClick={onClose}>
            {t('Rehne dein', 'रहने दें')}
          </Button>
          <Button type="submit" tone="primary" disabled={saving} data-sarthi-id="pin.save">
            {makesPin ? t('PIN save karein', 'PIN सेव करें') : t('Kholein', 'खोलें')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
