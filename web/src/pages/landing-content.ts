// Landing-page copy and pricing in one place, so it is easy to edit.
import type { IconName } from "../components/Icon";

// Shown as "Book a school demo" on the landing page. Leave empty to hide the button.
export const CONTACT_EMAIL = "";

export const AUDIENCES: { id: string; label: string; icon: IconName; headline: string; points: string[] }[] = [
  {
    id: "leaders",
    label: "School leaders",
    icon: "school",
    headline: "See what AI does in your school, and what it costs, every day.",
    points: [
      "One dashboard for AI usage, cost and blocked requests per school",
      "Set monthly and daily limits; AI stops at the limit if you want it to",
      "Every request is logged: who asked, which tool, tokens, cost and result",
    ],
  },
  {
    id: "teachers",
    label: "Teachers",
    icon: "doc",
    headline: "Report-card comments for a whole class in minutes, not evenings.",
    points: [
      "Marks, averages and attendance are calculated for you, never guessed",
      "AI writes a draft in English or Nepali; you edit, approve or reject it",
      "Nothing is printed until you approve it, and approved comments are locked",
    ],
  },
  {
    id: "parents",
    label: "Parents",
    icon: "user",
    headline: "Clear answers about your child, in your language.",
    points: [
      "Attendance, homework, fees and notices in English or नेपाली",
      "Bus arrival and pickup alerts so you know your child is safe",
      "Only your own child's information, never anyone else's",
    ],
  },
  {
    id: "accountants",
    label: "Accountants",
    icon: "wallet",
    headline: "Fee reminders and vouchers drafted for you, with exact totals.",
    points: [
      "Unpaid-fee lists and reminders with totals worked out to the paisa",
      "Bank-statement match suggestions and payroll pre-checks",
      "Everything is a draft until a second person approves it",
    ],
  },
];

export const FEATURES: { icon: IconName; title: string; text: string; status: "live" | "soon" }[] = [
  { icon: "doc", title: "Report-card comments", status: "live",
    text: "Facts from marks and attendance, wording from AI, approval from the class teacher. Print-ready sheets in one click." },
  { icon: "shield", title: "Safe AI gateway", status: "live",
    text: "Every AI call checks the user's role and the school's limits first, and tries a free rule-based answer before paying for AI." },
  { icon: "mask", title: "Student privacy built in", status: "live",
    text: "Names, IDs and phone numbers are replaced with placeholders before anything leaves your school, then restored in the answer." },
  { icon: "gauge", title: "AI cost meter", status: "live",
    text: "Live usage and cost against each school's limit, with alerts at your threshold and an optional hard block." },
  { icon: "chat", title: "Parent & student assistant", status: "soon",
    text: "Answers about attendance, homework, fees and notices in English and Nepali, any time of day." },
  { icon: "wallet", title: "Finance & HR drafts", status: "soon",
    text: "Fee reminders, payment vouchers, bank matching, payroll checks and leave cover, all waiting for approval." },
];

export const STEPS: { icon: IconName; title: string; text: string }[] = [
  { icon: "calc", title: "Code computes the facts",
    text: "Averages, attendance, trends and fee totals come straight from your data. AI never does the maths." },
  { icon: "spark", title: "AI writes the words",
    text: "With student names masked, the AI turns those facts into a clear, kind draft in English or Nepali." },
  { icon: "check", title: "A person approves",
    text: "A teacher or admin reads, edits and approves. Only then is anything printed or sent." },
];

export interface Plan {
  name: string;
  tagline: string;
  monthly: number | null; // NPR per month; null = talk to us
  students: string;
  features: string[];
  cta: string;
  featured?: boolean;
}

// Prices in Nepali rupees. Yearly billing = 10 months' price (2 months free).
export const PLANS: Plan[] = [
  {
    name: "Starter",
    tagline: "For small schools trying AI for the first time",
    monthly: 4999,
    students: "Up to 300 students",
    features: ["Report-card comments (EN / NE)", "AI cost meter and limits", "Name masking and full request log", "Email support"],
    cta: "Start with Starter",
  },
  {
    name: "School",
    tagline: "Everything a growing school needs",
    monthly: 12999,
    students: "Up to 1,500 students",
    features: ["Everything in Starter", "Parent & student assistant (coming soon)",
      "Transport, reception and library tools (coming soon)", "Finance & HR drafts (coming soon)",
      "Priority support and onboarding"],
    cta: "Choose School",
    featured: true,
  },
  {
    name: "Network",
    tagline: "For school groups and large campuses",
    monthly: null,
    students: "Unlimited students, many schools",
    features: ["Everything in School", "One dashboard across all schools", "Custom AI limits per school",
      "Dedicated success manager", "On-site training"],
    cta: "Talk to us",
  },
];

export const FAQS: { q: string; a: string }[] = [
  { q: "Does the AI decide students' marks or grades?",
    a: "No. Marks, averages, attendance and fee totals are always calculated by code from your own records. The AI only writes the wording around those facts, and a person approves it." },
  { q: "Do student names get sent to the AI provider?",
    a: "No. Names, student IDs and phone numbers are replaced with placeholders such as [STUDENT_1] before the request leaves Vidyro, and put back only in the final answer you see." },
  { q: "Can we control how much we spend on AI?",
    a: "Yes. Each school has monthly cost, monthly request and daily request limits. You choose the alert threshold, and whether AI is blocked when a limit is reached." },
  { q: "Does it work in Nepali?",
    a: "Yes. Report-card comments can be written in English or Nepali, and the parent assistant answers in the language the parent uses." },
  { q: "Who can see what?",
    a: "Every account belongs to one school and one role. Teachers see their classes, parents see only their own children, and every query is limited to the user's school." },
  { q: "How do we get started?",
    a: "Try the demo accounts on the sign-in page. When you are ready, we set up your school, import classes and marks, and train your staff." },
];
