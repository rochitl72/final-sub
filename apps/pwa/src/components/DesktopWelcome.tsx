import { Calculator, Sparkles, Users, ShieldCheck, Scale, Languages } from 'lucide-react';
import { FloatingLogo } from './Brand';

const TIPS = [
  { Icon: Calculator, title: 'Calculator', text: 'Pick location, road, vehicle and offence — get the exact fine and section.' },
  { Icon: Sparkles, title: 'AI Chat', text: 'Describe what happened in your own words, even with several people and offences.' },
  { Icon: Users, title: 'Who pays what', text: 'A person-by-person breakdown: who is liable, for which offence, and how much.' },
];

const TRUST = [
  { Icon: Scale, text: 'Facts come from a structured law graph, not the AI' },
  { Icon: ShieldCheck, text: 'Central fallback stated plainly when state data is thin' },
  { Icon: Languages, text: 'Answers in 11 Indian languages' },
];

/** Right pane on desktop before a chat is opened. */
export function DesktopWelcome({ onNew }: { onNew: (m: 'static' | 'dynamic') => void }) {
  return (
    <div className="bg-deep relative flex h-full flex-col items-center justify-center overflow-hidden p-10 text-center">
      <div className="bg-grid pointer-events-none absolute inset-0 animate-drift opacity-60 [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]" />
      <div className="relative flex flex-col items-center">
        <FloatingLogo size={96} />
        <h1 className="mt-6 font-display text-5xl font-bold tracking-tight text-white">DriveLegal</h1>
        <p className="mt-3 max-w-md text-[13.5px] leading-relaxed text-mist">Exact traffic fines, sections and who is liable — for any road incident in India.</p>
        <div className="mt-8 flex gap-3">
          <button type="button" onClick={() => onNew('static')} className="btn-primary"><Calculator size={17} /> New calculation</button>
          <button type="button" onClick={() => onNew('dynamic')} className="inline-flex items-center gap-2 rounded-2xl border border-accent/50 bg-accent/10 px-5 py-3.5 font-semibold text-white transition hover:bg-accent/20">
            <Sparkles size={17} className="text-accent" /> Ask the AI
          </button>
        </div>
        <div className="mt-10 grid w-full max-w-3xl gap-3 md:grid-cols-3">
          {TIPS.map(({ Icon, title, text }) => (
            <div key={title} className="rounded-2xl border border-navy-border bg-navy-card/90 p-4 text-left shadow-card backdrop-blur transition hover:-translate-y-0.5 hover:border-brand-light/50">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand/10 text-brand-pale"><Icon size={18} /></span>
              <div className="mt-3 font-semibold text-white">{title}</div>
              <div className="mt-1 text-sm leading-relaxed text-mist-soft">{text}</div>
            </div>
          ))}
        </div>
        <ul className="mt-8 flex flex-wrap justify-center gap-x-6 gap-y-2 text-xs text-mist-soft">
          {TRUST.map(({ Icon, text }) => (
            <li key={text} className="flex items-center gap-1.5"><Icon size={13} className="text-brand-pale" /> {text}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
