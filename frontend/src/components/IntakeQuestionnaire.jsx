import { useState } from "react";

/**
 * Defines the five screening instruments shown to the patient. Each answer
 * scale maps directly to the point values the backend scoring algorithm
 * expects (see backend/app/algorithms/intake_screening.py).
 */
export const QUESTIONNAIRES = [
  {
    key: "phq9",
    title: "Mood & energy",
    instructions: "Over the last 2 weeks, how often have you been bothered by:",
    scale: ["Not at all", "Several days", "More than half the days", "Nearly every day"],
    items: [
      "Little interest or pleasure in doing things",
      "Feeling down, depressed, or hopeless",
      "Trouble falling or staying asleep, or sleeping too much",
      "Feeling tired or having little energy",
      "Poor appetite or overeating",
      "Feeling bad about yourself, or that you've let people down",
      "Trouble concentrating on things",
      "Moving or speaking noticeably slowly, or the opposite -- being fidgety/restless",
      "Thoughts that you'd be better off not around, or of hurting yourself",
    ],
  },
  {
    key: "gad7",
    title: "Worry & tension",
    instructions: "Over the last 2 weeks, how often have you been bothered by:",
    scale: ["Not at all", "Several days", "More than half the days", "Nearly every day"],
    items: [
      "Feeling nervous, anxious, or on edge",
      "Not being able to stop or control worrying",
      "Worrying too much about different things",
      "Trouble relaxing",
      "Being so restless that it's hard to sit still",
      "Becoming easily annoyed or irritable",
      "Feeling afraid as if something awful might happen",
    ],
  },
  {
    key: "pc_ptsd5",
    title: "Difficult experiences",
    instructions: "In the past month, have you:",
    scale: ["No", "Yes"],
    items: [
      "Had nightmares about a stressful experience, or thought about it when you didn't want to?",
      "Tried hard not to think about it, or avoided situations that reminded you of it?",
      "Been constantly on guard, watchful, or easily startled?",
      "Felt numb or detached from people, activities, or your surroundings?",
      "Felt guilty, or unable to stop blaming yourself or others, because of it?",
    ],
  },
  {
    key: "ocd_screen",
    title: "Repetitive thoughts & routines",
    instructions: "Over the last month, how much have you experienced:",
    scale: ["Not at all", "A little", "Moderately", "A lot", "Extremely"],
    items: [
      "Unwanted thoughts that keep coming back and are hard to stop",
      "Feeling driven to repeat actions (checking, washing, counting) even when you don't want to",
      "Spending significant time each day on these thoughts or behaviors",
      "Feeling distressed when unable to complete a repeated behavior",
      "These thoughts or behaviors interfering with daily responsibilities",
    ],
  },
  {
    key: "mania_screen",
    title: "Energy & mood swings",
    instructions: "Have you ever had a period of several days where:",
    scale: ["No", "Yes"],
    items: [
      "You felt unusually energetic, upbeat, or \"wired\" for no clear reason?",
      "You needed much less sleep than usual and didn't miss it?",
      "You talked much faster than usual, or your thoughts felt like they were racing?",
      "You felt much more self-confident than usual?",
      "You made impulsive or risky decisions you wouldn't normally make?",
    ],
  },
];

export function emptyResponses() {
  const initial = {};
  for (const q of QUESTIONNAIRES) initial[q.key] = Array(q.items.length).fill(0);
  return initial;
}

export default function IntakeQuestionnaire({ responses, onChange, onComplete }) {
  const [step, setStep] = useState(0);
  const section = QUESTIONNAIRES[step];

  function setAnswer(itemIndex, value) {
    const next = { ...responses, [section.key]: [...responses[section.key]] };
    next[section.key][itemIndex] = value;
    onChange(next);
  }

  const answered = responses[section.key].every((v) => v !== null && v !== undefined);

  // The PHQ-9's last item asks about self-harm/suicidal ideation. ANY
  // non-zero answer surfaces crisis resources immediately -- this is a
  // safety-critical response, not just another data point feeding a score.
  const selfHarmItemIndex = section.key === "phq9" ? section.items.length - 1 : -1;
  const selfHarmFlagged =
    selfHarmItemIndex >= 0 && responses.phq9[selfHarmItemIndex] > 0;

  return (
    <div className="intake-wizard">
      <div className="intake-progress">
        {QUESTIONNAIRES.map((q, i) => (
          <div key={q.key} className={"intake-step-dot" + (i === step ? " active" : i < step ? " done" : "")} />
        ))}
      </div>
      <h3 className="intake-section-title">{section.title}</h3>
      <p className="intake-instructions">{section.instructions}</p>

      {section.items.map((item, itemIndex) => (
        <div className="intake-item" key={itemIndex}>
          <p className="intake-item-text">{item}</p>
          <div className="intake-scale">
            {section.scale.map((label, scaleValue) => (
              <label key={scaleValue} className="intake-scale-option">
                <input
                  type="radio"
                  name={`${section.key}-${itemIndex}`}
                  checked={responses[section.key][itemIndex] === scaleValue}
                  onChange={() => setAnswer(itemIndex, scaleValue)}
                />
                {label}
              </label>
            ))}
          </div>
          {itemIndex === selfHarmItemIndex && selfHarmFlagged && (
            <div className="crisis-banner" role="alert">
              <strong>You don't have to face this alone.</strong>
              <p>
                Thank you for sharing that. Support is available right now, any time of day:
              </p>
              <ul>
                <li>In the US: call or text <strong>988</strong> (Suicide &amp; Crisis Lifeline)</li>
                <li>In the UK &amp; Ireland: call Samaritans at <strong>116 123</strong></li>
                <li>Elsewhere: please contact your local emergency number or a trusted person nearby</li>
              </ul>
              <p>
                It's completely fine to continue this form -- a member of our clinical team
                will also review your responses directly.
              </p>
            </div>
          )}
        </div>
      ))}

      <div className="intake-nav">
        <button
          type="button"
          className="btn btn-ghost"
          disabled={step === 0}
          onClick={() => setStep((s) => Math.max(0, s - 1))}
        >
          Back
        </button>
        <span className="intake-step-label">
          Section {step + 1} of {QUESTIONNAIRES.length}
        </span>
        {step < QUESTIONNAIRES.length - 1 ? (
          <button
            type="button"
            className="btn btn-primary"
            disabled={!answered}
            onClick={() => setStep((s) => Math.min(QUESTIONNAIRES.length - 1, s + 1))}
          >
            Next
          </button>
        ) : (
          <button type="button" className="btn btn-primary" disabled={!answered} onClick={onComplete}>
            See my results
          </button>
        )}
      </div>
    </div>
  );
}