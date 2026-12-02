import { Icon } from "./Icon";

export interface StepDef { id: number; title: string; subtitle: string; done?: boolean; planned?: boolean }

export default function Stepper({ steps, active, onSelect }: { steps: StepDef[]; active: number; onSelect: (id: number) => void }) {
  return (
    <nav className="stepper" aria-label="Deployment steps">
      {steps.map((s) => (
        <button key={s.id} className={`step ${active === s.id ? "active" : ""} ${s.done ? "done" : ""}`}
          onClick={() => onSelect(s.id)} aria-current={active === s.id ? "step" : undefined}>
          <span className="step-num">
            Step {s.id}
            {s.done && <Icon name="check" size={13} className="ok" />}
            {s.planned && <span className="badge soon">Soon</span>}
          </span>
          <span className="step-title">{s.title}</span>
          <span className="step-sub">{s.subtitle}</span>
        </button>
      ))}
    </nav>
  );
}
