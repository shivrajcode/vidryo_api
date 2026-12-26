import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { usePageTitle } from "../components/AppShell";
import { Icon } from "../components/Icon";
import { EmptyState, ErrorBanner, Notice, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { humanize } from "../lib/format";
import { invalidate, useApi } from "../lib/useApi";
import "./FinanceHr.css";

type Bucket = "not_due" | "under_1m" | "1_to_3m" | "over_3m";
type ReminderBucket = Exclude<Bucket, "not_due">;
type SortField =
  | "student_name"
  | "student_code"
  | "class_name"
  | "title"
  | "due_date"
  | "days_overdue"
  | "amount_due"
  | "status";

interface FeePaymentRow {
  id: string;
  amount: string;
  paid_on: string;
  method: string;
  reference: string | null;
}

interface FeeDuesRow {
  student_id: string;
  student_name: string;
  student_code: string;
  class_name: string | null;
  invoice_id: string;
  title: string;
  amount: string;
  paid_amount: string;
  amount_due: string;
  due_date: string;
  days_overdue: number;
  bucket: Bucket;
  status: "unpaid" | "partial";
  payments: FeePaymentRow[];
}

interface FeeDuesSummary {
  invoice_count: number;
  student_count: number;
  total_due: string;
  overdue_due: string;
  not_due: string;
  under_1m: string;
  one_to_three_months: string;
  over_3m: string;
}

interface FeeDuesOut {
  rows: FeeDuesRow[];
  summary: FeeDuesSummary;
  total_count: number;
  page: number;
  page_size: number;
  class_names: string[];
  fee_titles: string[];
}

interface DefaulterRow {
  student_id: string;
  student_name: string;
  student_code: string;
  class_name: string | null;
  invoice_id: string;
  title: string;
  amount_due: string;
  due_date: string;
  days_overdue: number;
  bucket: ReminderBucket;
}

interface DefaultersOut {
  count: number;
  total_due: string;
  rows: DefaulterRow[];
  worked_out: string[];
}

interface DraftRow {
  id: string;
  module: string;
  draft_type: string;
  status: string;
  content: Record<string, unknown>;
  computed_totals: Record<string, unknown> | null;
  created_by: string | null;
  created_at: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
}

interface DraftCreateOut {
  draft: DraftRow;
  message: string;
  worked_out: string[];
}

interface PayrollPreflightOut {
  month: string;
  staff_count: number;
  issue_count: number;
  issues: { staff_id: string; issue: string; days?: number }[];
  total: string;
  message: string;
  worked_out: string[];
}

interface AskOut {
  answer: string;
  route: string;
  tool_key: string;
  request_id: string | null;
  worked_out: string[];
  draft_id: string | null;
  kind: "answer" | "draft" | "refused";
}

type TabId = "fees" | "reminders" | "voucher" | "bank" | "payroll" | "cover";

const TABS: { id: TabId; label: string }[] = [
  { id: "fees", label: "Fees & dues" },
  { id: "reminders", label: "Nepali reminder" },
  { id: "voucher", label: "Voucher" },
  { id: "bank", label: "Bank match" },
  { id: "payroll", label: "Pay check" },
  { id: "cover", label: "Leave cover" },
];

const QUICK_CHIPS = [
  "Show fee aging summary",
  "Who owes the most in fees?",
  "Draft Nepali fee reminders for overdue accounts",
  "Draft a voucher for electricity Rs 12,500 via eSewa",
  "Run payroll check before month end",
];

const DRAFT_LABELS: Record<string, string> = {
  fee_reminder: "Fee reminder",
  voucher: "Payment voucher",
  bank_match: "Bank match",
  substitute_cover: "Leave cover",
  payroll_check: "Payroll check",
  leave_impact: "Leave impact",
};

const FEE_PAGE_SIZE = 25;

interface FeeFilters {
  search: string;
  class_name: string;
  title: string;
  bucket: string;
  fee_status: string;
  min_amount: string;
  max_amount: string;
}

const EMPTY_FILTERS: FeeFilters = {
  search: "",
  class_name: "",
  title: "",
  bucket: "",
  fee_status: "",
  min_amount: "",
  max_amount: "",
};

function moneyText(value: unknown): string {
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(String(value ?? "0"));
  if (!match) return `Rs ${String(value ?? "0")}`;
  const grouped = BigInt(match[2]).toLocaleString("en-IN");
  const fraction = (match[3] || "").padEnd(2, "0").slice(0, 2);
  return `Rs ${match[1]}${grouped}.${fraction}`;
}

function feeAgeLabel(row: FeeDuesRow): string {
  if (row.bucket === "not_due") return "Not overdue";
  return `${row.days_overdue} day${row.days_overdue === 1 ? "" : "s"}`;
}

function prettyTotals(totals: Record<string, unknown> | null): string {
  if (!totals || typeof totals !== "object") return "No totals";
  return Object.entries(totals)
    .map(([k, v]) => `${humanize(k)}: ${String(v)}`)
    .join(" · ");
}

function buildFeeQuery(
  filters: FeeFilters,
  sortBy: SortField,
  sortDir: "asc" | "desc",
  page: number,
  pageSize = FEE_PAGE_SIZE,
): string {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    sort_by: sortBy,
    sort_dir: sortDir,
  });
  for (const [k, v] of Object.entries(filters)) {
    const trimmed = v.trim();
    if (trimmed) params.set(k, trimmed);
  }
  return params.toString();
}

function csvCell(value: unknown): string {
  return `"${String(value ?? "").replaceAll('"', '""')}"`;
}

function DraftResultCard({ result }: { result: DraftCreateOut }) {
  return (
    <article className="fh-draft">
      <strong>{result.message || "Draft created for review."}</strong>
      {result.worked_out.length > 0 && (
        <ul className="fh-worked">
          {result.worked_out.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      )}
      <details>
        <summary>Review draft contents</summary>
        <pre>{JSON.stringify(result.draft.content ?? {}, null, 2)}</pre>
      </details>
    </article>
  );
}

export default function FinanceHr() {
  usePageTitle("Finance & HR");
  const me = useMe();

  const now = useMemo(() => new Date(), []);
  const defaultMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const defaultDate = `${defaultMonth}-${String(now.getDate()).padStart(2, "0")}`;

  // Tabs
  const [activeTab, setActiveTab] = useState<TabId>("fees");
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const selectTab = (id: TabId, focus = false) => {
    setActiveTab(id);
    const el = tabRefs.current[id];
    if (el) {
      el.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (focus) el.focus();
    }
  };

  const onTabKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const idx = TABS.findIndex((t) => t.id === activeTab);
    if (idx < 0) return;
    let next = -1;
    if (e.key === "ArrowRight") next = (idx + 1) % TABS.length;
    else if (e.key === "ArrowLeft") next = (idx - 1 + TABS.length) % TABS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = TABS.length - 1;
    if (next >= 0) {
      e.preventDefault();
      selectTab(TABS[next].id, true);
    }
  };

  // Fees & dues state
  const [draftFilters, setDraftFilters] = useState<FeeFilters>(EMPTY_FILTERS);
  const [appliedFilters, setAppliedFilters] = useState<FeeFilters>(EMPTY_FILTERS);
  const [sortBy, setSortBy] = useState<SortField>("due_date");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);
  const [sortAnnouncement, setSortAnnouncement] = useState("");

  const feeQuery = useMemo(
    () => buildFeeQuery(appliedFilters, sortBy, sortDir, page),
    [appliedFilters, sortBy, sortDir, page],
  );
  const fees = useApi<FeeDuesOut>(`/api/finance-hr/fees/dues?${feeQuery}`);
  const drafts = useApi<DraftRow[]>("/api/finance-hr/drafts");

  const [selectedInvoices, setSelectedInvoices] = useState<Set<string>>(new Set());
  const [expandedInvoices, setExpandedInvoices] = useState<Set<string>>(new Set());
  const [feeActionError, setFeeActionError] = useState<unknown>(null);
  const [exporting, setExporting] = useState(false);
  const [remindingSelected, setRemindingSelected] = useState(false);
  const selectAllRef = useRef<HTMLInputElement>(null);

  const feeRows = fees.data?.rows ?? [];
  const allVisibleSelected = feeRows.length > 0 && feeRows.every((r) => selectedInvoices.has(r.invoice_id));
  const someVisibleSelected = feeRows.some((r) => selectedInvoices.has(r.invoice_id)) && !allVisibleSelected;

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = someVisibleSelected;
    }
  }, [someVisibleSelected]);

  const refreshDrafts = () => {
    invalidate("/api/finance-hr/drafts");
    void drafts.reload();
  };

  const toggleSort = (col: SortField, label: string) => {
    const nextDir: "asc" | "desc" = sortBy === col && sortDir === "asc" ? "desc" : "asc";
    setSortBy(col);
    setSortDir(nextDir);
    setPage(1);
    setSortAnnouncement(`Sorted by ${label}, ${nextDir === "asc" ? "ascending" : "descending"}`);
  };

  const onApplyFilters = (e: FormEvent) => {
    e.preventDefault();
    setAppliedFilters(draftFilters);
    setPage(1);
  };

  const onResetFilters = () => {
    setDraftFilters(EMPTY_FILTERS);
    setAppliedFilters(EMPTY_FILTERS);
    setSortBy("due_date");
    setSortDir("asc");
    setPage(1);
  };

  const toggleInvoiceSelection = (id: string, checked: boolean) => {
    setSelectedInvoices((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  };

  const togglePageSelection = (checked: boolean) => {
    setSelectedInvoices((prev) => {
      const next = new Set(prev);
      for (const row of feeRows) {
        if (checked) next.add(row.invoice_id);
        else next.delete(row.invoice_id);
      }
      return next;
    });
  };

  const toggleExpanded = (id: string) => {
    setExpandedInvoices((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const exportCsv = async () => {
    setFeeActionError(null);
    setExporting(true);
    try {
      const first = await api<FeeDuesOut>(
        `/api/finance-hr/fees/dues?${buildFeeQuery(appliedFilters, sortBy, sortDir, 1, 100)}`,
      );
      const rows = [...first.rows];
      const pages = Math.ceil((first.total_count || 0) / 100);
      for (let p = 2; p <= pages; p += 1) {
        const batch = await api<FeeDuesOut>(
          `/api/finance-hr/fees/dues?${buildFeeQuery(appliedFilters, sortBy, sortDir, p, 100)}`,
        );
        rows.push(...batch.rows);
      }
      const columns: [string, keyof FeeDuesRow][] = [
        ["Student", "student_name"],
        ["Student ID", "student_code"],
        ["Class", "class_name"],
        ["Fee title", "title"],
        ["Due date", "due_date"],
        ["Days overdue", "days_overdue"],
        ["Original amount", "amount"],
        ["Paid amount", "paid_amount"],
        ["Balance", "amount_due"],
        ["Status", "status"],
      ];
      const csv = [
        columns.map(([label]) => csvCell(label)).join(","),
        ...rows.map((row) => columns.map(([, key]) => csvCell(row[key])).join(",")),
      ].join("\r\n");
      const url = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "fee-dues.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setFeeActionError(err);
    } finally {
      setExporting(false);
    }
  };

  // Global notice / error for ask & draft queue
  const [notice, setNotice] = useState("");
  const [queueError, setQueueError] = useState<unknown>(null);

  const draftSelectedReminders = async () => {
    setFeeActionError(null);
    if (selectedInvoices.size > 500) {
      setFeeActionError(new Error("Select no more than 500 invoices per reminder draft."));
      return;
    }
    setRemindingSelected(true);
    try {
      const res = await api<DraftCreateOut>("/api/finance-hr/drafts/fee-reminder", {
        method: "POST",
        body: { invoice_ids: [...selectedInvoices], language: "ne" },
      });
      setNotice(res.message || "Reminder draft created. It has not been sent.");
      setSelectedInvoices(new Set());
      refreshDrafts();
    } catch (err) {
      setFeeActionError(err);
    } finally {
      setRemindingSelected(false);
    }
  };

  // Nepali reminder workflow state
  const [remBucket, setRemBucket] = useState<ReminderBucket>("1_to_3m");
  const [remClass, setRemClass] = useState("");
  const [remLang, setRemLang] = useState<"ne" | "en">("ne");
  const [remPreview, setRemPreview] = useState<DefaultersOut | null>(null);
  const [remCreated, setRemCreated] = useState<DraftCreateOut | null>(null);
  const [remBusy, setRemBusy] = useState<"preview" | "create" | null>(null);
  const [remError, setRemError] = useState<unknown>(null);

  const previewReminders = async () => {
    setRemError(null);
    setRemCreated(null);
    setRemBusy("preview");
    try {
      const params = new URLSearchParams({ bucket: remBucket });
      if (remClass.trim()) params.set("class_name", remClass.trim());
      const data = await api<DefaultersOut>(`/api/finance-hr/defaulters?${params}`);
      setRemPreview(data);
    } catch (err) {
      setRemPreview(null);
      setRemError(err);
    } finally {
      setRemBusy(null);
    }
  };

  const createReminderDraft = async (e: FormEvent) => {
    e.preventDefault();
    setRemError(null);
    setRemBusy("create");
    try {
      const res = await api<DraftCreateOut>("/api/finance-hr/drafts/fee-reminder", {
        method: "POST",
        body: {
          bucket: remBucket,
          class_name: remClass.trim() || null,
          language: remLang,
        },
      });
      setRemCreated(res);
      setRemPreview(null);
      refreshDrafts();
    } catch (err) {
      setRemError(err);
    } finally {
      setRemBusy(null);
    }
  };

  // Voucher workflow state
  const [voucherType, setVoucherType] = useState<"PV" | "JV" | "RV" | "CV">("PV");
  const [voucherAmount, setVoucherAmount] = useState("");
  const [voucherDebit, setVoucherDebit] = useState("Utilities");
  const [voucherCredit, setVoucherCredit] = useState("eSewa");
  const [voucherDate, setVoucherDate] = useState(defaultDate);
  const [voucherNarration, setVoucherNarration] = useState("Expense payment");
  const [voucherResult, setVoucherResult] = useState<DraftCreateOut | null>(null);
  const [voucherBusy, setVoucherBusy] = useState(false);
  const [voucherError, setVoucherError] = useState<unknown>(null);

  const createVoucher = async (e: FormEvent) => {
    e.preventDefault();
    setVoucherError(null);
    setVoucherBusy(true);
    try {
      const res = await api<DraftCreateOut>("/api/finance-hr/drafts/voucher", {
        method: "POST",
        body: {
          voucher_type: voucherType,
          amount: voucherAmount,
          debit_account: voucherDebit.trim(),
          credit_account: voucherCredit.trim(),
          narration: voucherNarration.trim(),
          txn_date: voucherDate || null,
        },
      });
      setVoucherResult(res);
      refreshDrafts();
    } catch (err) {
      setVoucherError(err);
    } finally {
      setVoucherBusy(false);
    }
  };

  // Bank match workflow state
  const [bankNote, setBankNote] = useState("Match bank lines against fee payments");
  const [bankResult, setBankResult] = useState<DraftCreateOut | null>(null);
  const [bankBusy, setBankBusy] = useState(false);
  const [bankError, setBankError] = useState<unknown>(null);

  const createBankMatch = async (e: FormEvent) => {
    e.preventDefault();
    setBankError(null);
    setBankBusy(true);
    try {
      const res = await api<DraftCreateOut>("/api/finance-hr/drafts/bank-match", {
        method: "POST",
        body: { note: bankNote.trim() },
      });
      setBankResult(res);
      refreshDrafts();
    } catch (err) {
      setBankError(err);
    } finally {
      setBankBusy(false);
    }
  };

  // Payroll preflight state
  const [payrollMonth, setPayrollMonth] = useState(defaultMonth);
  const [payrollResult, setPayrollResult] = useState<PayrollPreflightOut | null>(null);
  const [payrollBusy, setPayrollBusy] = useState(false);
  const [payrollError, setPayrollError] = useState<unknown>(null);

  const runPayroll = async (e: FormEvent) => {
    e.preventDefault();
    setPayrollError(null);
    setPayrollBusy(true);
    try {
      const res = await api<PayrollPreflightOut>("/api/finance-hr/payroll/preflight", {
        method: "POST",
        body: { month: `${payrollMonth}-01` },
      });
      setPayrollResult(res);
    } catch (err) {
      setPayrollError(err);
    } finally {
      setPayrollBusy(false);
    }
  };

  // Leave cover state
  const [coverStaff, setCoverStaff] = useState("");
  const [coverDays, setCoverDays] = useState("3");
  const [coverType, setCoverType] = useState<"casual" | "sick" | "annual" | "unpaid" | "other">("casual");
  const [coverResult, setCoverResult] = useState<DraftCreateOut | null>(null);
  const [coverBusy, setCoverBusy] = useState(false);
  const [coverError, setCoverError] = useState<unknown>(null);

  const createLeaveCover = async (e: FormEvent) => {
    e.preventDefault();
    setCoverError(null);
    setCoverBusy(true);
    try {
      const res = await api<DraftCreateOut>("/api/finance-hr/drafts/leave-cover", {
        method: "POST",
        body: {
          staff_name: coverStaff.trim(),
          days: Number(coverDays),
          leave_type: coverType,
        },
      });
      setCoverResult(res);
      refreshDrafts();
    } catch (err) {
      setCoverError(err);
    } finally {
      setCoverBusy(false);
    }
  };

  // Ask assistant state
  const [question, setQuestion] = useState("");
  const [askBusy, setAskBusy] = useState(false);
  const [askReply, setAskReply] = useState<AskOut | null>(null);
  const [askError, setAskError] = useState<unknown>(null);

  const runAsk = async (raw?: string) => {
    const q = (raw ?? question).trim();
    if (!q || askBusy) return;
    setQuestion(q);
    setAskError(null);
    setNotice("");
    setAskBusy(true);
    try {
      const data = await api<AskOut>("/api/finance-hr/ask", {
        method: "POST",
        body: { question: q, language: "en" },
      });
      setAskReply(data);
      refreshDrafts();
    } catch (err) {
      setAskError(err);
    } finally {
      setAskBusy(false);
    }
  };

  // Draft review action
  const [reviewingId, setReviewingId] = useState<string | null>(null);

  const reviewDraft = async (id: string, act: "approve" | "reject") => {
    setQueueError(null);
    setNotice("");
    setReviewingId(`${id}:${act}`);
    try {
      await api<DraftRow>(`/api/finance-hr/drafts/${encodeURIComponent(id)}/${act}`, {
        method: "POST",
        body: { note: "" },
      });
      setNotice(
        act === "approve"
          ? "Agreed. Still not posted or sent."
          : "Rejected. Nothing was posted or sent.",
      );
      refreshDrafts();
    } catch (err) {
      setQueueError(err);
    } finally {
      setReviewingId(null);
    }
  };

  const summary = fees.data?.summary;
  const totalCount = fees.data?.total_count ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalCount / FEE_PAGE_SIZE));

  const sortableHeader = (col: SortField, label: string) => (
    <th
      scope="col"
      aria-sort={sortBy === col ? (sortDir === "asc" ? "ascending" : "descending") : undefined}
    >
      <button
        type="button"
        aria-description="Sortable"
        onClick={() => toggleSort(col, label)}
      >
        {label}
      </button>
    </th>
  );

  const bankMatches = ((bankResult?.draft.content?.matches as Record<string, unknown>[] | undefined) ?? []);
  const bankMissing = ((bankResult?.draft.content?.missing as Record<string, unknown>[] | undefined) ?? []);

  return (
    <div className="page">
      <div className="fh-hero">
        <h2>Fees, collections &amp; Finance / HR drafts</h2>
        <p className="fh-lead">
          Review outstanding fees and payment history. Totals are calculated by code; reminders,
          vouchers, bank matches and leave covers remain drafts until a second person agrees.
        </p>
      </div>

      <div
        className="fh-tabs"
        role="tablist"
        aria-label="Finance and HR tools"
        onKeyDown={onTabKeyDown}
      >
        {TABS.map((tab) => {
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[tab.id] = el;
              }}
              type="button"
              role="tab"
              id={`fh-tab-${tab.id}`}
              aria-selected={selected}
              tabIndex={selected ? 0 : -1}
              onClick={() => selectTab(tab.id)}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === "fees" && (
        <section className="card" role="tabpanel" aria-labelledby="fh-tab-fees">
          <div className="fh-section-head">
            <div>
              <h3>Fees &amp; dues</h3>
              <p className="fh-subtext">
                Balances are invoice amount less recorded payments. Fully paid invoices are excluded.
              </p>
            </div>
            <div className="actions fh-no-print">
              <button type="button" className="secondary" onClick={exportCsv} disabled={exporting}>
                {exporting ? "Exporting…" : "Export CSV"}
              </button>
              <button type="button" className="secondary" onClick={() => window.print()}>
                <Icon name="printer" /> Print
              </button>
            </div>
          </div>

          {summary ? (
            <>
              <div className="fh-summary-grid">
                <div className="fh-stat">
                  <span>Outstanding (matching filters)</span>
                  <strong>{moneyText(summary.total_due)}</strong>
                </div>
                <div className="fh-stat">
                  <span>Students with dues</span>
                  <strong>{summary.student_count}</strong>
                </div>
                <div className="fh-stat">
                  <span>Overdue</span>
                  <strong>{moneyText(summary.overdue_due)}</strong>
                </div>
                <div className="fh-stat">
                  <span>Matching invoices</span>
                  <strong>{summary.invoice_count}</strong>
                </div>
              </div>
              <p className="fh-subtext">
                Aging: Not overdue {moneyText(summary.not_due)} · Under 1 month {moneyText(summary.under_1m)} ·
                1–3 months {moneyText(summary.one_to_three_months)} · Over 3 months {moneyText(summary.over_3m)}
              </p>
            </>
          ) : (
            <div className="fh-summary-grid">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="fh-stat" />
              ))}
            </div>
          )}

          <form className="fh-filters" onSubmit={onApplyFilters}>
            <label>
              Search student / code / fee
              <input
                type="search"
                placeholder="Name, ID or invoice title"
                value={draftFilters.search}
                onChange={(e) => setDraftFilters({ ...draftFilters, search: e.target.value })}
              />
            </label>
            <label>
              Class
              <select
                value={draftFilters.class_name}
                onChange={(e) => setDraftFilters({ ...draftFilters, class_name: e.target.value })}
              >
                <option value="">All classes</option>
                {(fees.data?.class_names ?? []).map((cls) => (
                  <option key={cls} value={cls}>{cls}</option>
                ))}
              </select>
            </label>
            <label>
              Fee title
              <select
                value={draftFilters.title}
                onChange={(e) => setDraftFilters({ ...draftFilters, title: e.target.value })}
              >
                <option value="">All fee titles</option>
                {(fees.data?.fee_titles ?? []).map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </label>
            <label>
              Overdue age
              <select
                value={draftFilters.bucket}
                onChange={(e) => setDraftFilters({ ...draftFilters, bucket: e.target.value })}
              >
                <option value="">All ages</option>
                <option value="not_due">Not overdue</option>
                <option value="under_1m">Under 1 month</option>
                <option value="1_to_3m">1–3 months</option>
                <option value="over_3m">Over 3 months</option>
              </select>
            </label>
            <label>
              Payment status
              <select
                value={draftFilters.fee_status}
                onChange={(e) => setDraftFilters({ ...draftFilters, fee_status: e.target.value })}
              >
                <option value="">Unpaid &amp; partial</option>
                <option value="unpaid">Unpaid</option>
                <option value="partial">Partial</option>
              </select>
            </label>
            <label>
              Minimum balance
              <input
                type="number"
                min="0"
                step="0.01"
                placeholder="Rs"
                value={draftFilters.min_amount}
                onChange={(e) => setDraftFilters({ ...draftFilters, min_amount: e.target.value })}
              />
            </label>
            <label>
              Maximum balance
              <input
                type="number"
                min="0"
                step="0.01"
                placeholder="Rs"
                value={draftFilters.max_amount}
                onChange={(e) => setDraftFilters({ ...draftFilters, max_amount: e.target.value })}
              />
            </label>
            <div className="actions fh-filter-actions">
              <button type="submit">Apply filters</button>
              <button type="button" className="secondary" onClick={onResetFilters}>
                Reset
              </button>
            </div>
          </form>

          <ErrorBanner error={fees.error || feeActionError} onRetry={fees.reload} />

          <div className="actions fh-no-print" style={{ marginBottom: 10 }}>
            <button
              type="button"
              disabled={selectedInvoices.size === 0 || remindingSelected}
              onClick={draftSelectedReminders}
            >
              {remindingSelected ? "Drafting…" : "Draft reminders for selected"}
            </button>
            <span className="muted small">{selectedInvoices.size} selected</span>
          </div>

          <div className="fh-sr-only" role="status">{sortAnnouncement}</div>

          {fees.loading && !fees.data ? (
            <Skeleton className="card-skeleton tall" />
          ) : feeRows.length === 0 ? (
            <EmptyState title="No fee dues match these filters">
              Try resetting filters or check another class or overdue bucket.
            </EmptyState>
          ) : (
            <div className="fh-table-wrap" tabIndex={0} role="region" aria-label="Outstanding fee invoices">
              <table className="fh-table">
                <thead>
                  <tr>
                    <th scope="col" className="fh-no-print">
                      <input
                        ref={selectAllRef}
                        type="checkbox"
                        aria-label="Select visible invoices"
                        checked={allVisibleSelected}
                        onChange={(e) => togglePageSelection(e.target.checked)}
                      />
                    </th>
                    {sortableHeader("student_name", "Student")}
                    {sortableHeader("student_code", "ID")}
                    {sortableHeader("class_name", "Class")}
                    {sortableHeader("title", "Fee title")}
                    {sortableHeader("due_date", "Due date")}
                    {sortableHeader("days_overdue", "Age")}
                    {sortableHeader("amount_due", "Balance")}
                    {sortableHeader("status", "Status")}
                    <th scope="col" className="fh-no-print">History</th>
                  </tr>
                </thead>
                <tbody>
                  {feeRows.map((row) => {
                    const expanded = expandedInvoices.has(row.invoice_id);
                    return (
                      <Fragment key={row.invoice_id}>
                        <tr>
                          <td className="fh-no-print">
                            <input
                              type="checkbox"
                              aria-label={`Select invoice for ${row.student_name}`}
                              checked={selectedInvoices.has(row.invoice_id)}
                              onChange={(e) => toggleInvoiceSelection(row.invoice_id, e.target.checked)}
                            />
                          </td>
                          <td>{row.student_name}</td>
                          <td>{row.student_code || "—"}</td>
                          <td>{row.class_name || "—"}</td>
                          <td>{row.title}</td>
                          <td>{row.due_date}</td>
                          <td>{feeAgeLabel(row)}</td>
                          <td><strong>{moneyText(row.amount_due)}</strong></td>
                          <td>
                            <span className={`badge ${row.status === "partial" ? "warn" : ""}`}>
                              {row.status}
                            </span>
                          </td>
                          <td className="fh-no-print">
                            <button
                              type="button"
                              className="secondary small-btn"
                              onClick={() => toggleExpanded(row.invoice_id)}
                            >
                              {expanded ? "Hide" : "Payments"} ({row.payments.length})
                            </button>
                          </td>
                        </tr>
                        {expanded && (
                          <tr className="fh-detail-row">
                            <td colSpan={10}>
                              <strong>Invoice:</strong> {moneyText(row.amount)} original ·{" "}
                              {moneyText(row.paid_amount)} paid · {moneyText(row.amount_due)} remaining
                              <div style={{ marginTop: 8 }}>
                                {row.payments.length > 0 ? (
                                  <div className="table-wrap">
                                    <table className="fh-subtable">
                                      <thead>
                                        <tr>
                                          <th scope="col">Paid on</th>
                                          <th scope="col">Amount</th>
                                          <th scope="col">Method</th>
                                          <th scope="col">Reference</th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {row.payments.map((p) => (
                                          <tr key={p.id}>
                                            <td>{p.paid_on}</td>
                                            <td>{moneyText(p.amount)}</td>
                                            <td>{p.method}</td>
                                            <td>{p.reference || "—"}</td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </div>
                                ) : (
                                  <span className="muted small">No payments recorded for this invoice.</span>
                                )}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="fh-pagination fh-no-print">
            <span className="muted small">
              Page {page} of {totalPages} · {totalCount} matching invoices
            </span>
            <div className="actions">
              <button
                type="button"
                className="secondary"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="secondary"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </section>
      )}

      {activeTab === "reminders" && (
        <section className="card" role="tabpanel" aria-labelledby="fh-tab-reminders">
          <div className="fh-section-head">
            <div>
              <h3>Fee reminder drafts</h3>
              <p className="fh-subtext">
                Preview overdue accounts first. Reminders are not sent automatically.
              </p>
            </div>
          </div>
          <form className="fh-form-grid" onSubmit={createReminderDraft}>
            <label>
              Overdue period
              <select
                value={remBucket}
                onChange={(e) => {
                  setRemBucket(e.target.value as ReminderBucket);
                  setRemPreview(null);
                  setRemCreated(null);
                }}
              >
                <option value="under_1m">Under 1 month</option>
                <option value="1_to_3m">1–3 months</option>
                <option value="over_3m">Over 3 months</option>
              </select>
            </label>
            <label>
              Class (optional)
              <input
                type="text"
                placeholder="e.g. Grade 8"
                value={remClass}
                onChange={(e) => {
                  setRemClass(e.target.value);
                  setRemPreview(null);
                  setRemCreated(null);
                }}
              />
            </label>
            <label>
              Reminder language
              <select value={remLang} onChange={(e) => setRemLang(e.target.value as "ne" | "en")}>
                <option value="ne">Nepali</option>
                <option value="en">English</option>
              </select>
            </label>
            <div className="actions fh-form-wide">
              <button
                type="button"
                className="secondary"
                disabled={remBusy !== null}
                onClick={previewReminders}
              >
                {remBusy === "preview" ? "Loading…" : "Preview recipients"}
              </button>
              <button
                type="submit"
                disabled={!remPreview || remPreview.rows.length === 0 || remBusy !== null}
              >
                {remBusy === "create" ? "Creating…" : "Create reminder draft"}
              </button>
            </div>
          </form>

          <div className="fh-result">
            <ErrorBanner error={remError} />
            {remCreated ? (
              <DraftResultCard result={remCreated} />
            ) : remPreview ? (
              remPreview.rows.length === 0 ? (
                <EmptyState title="No overdue invoices match these filters">
                  No reminder draft can be created for an empty list.
                </EmptyState>
              ) : (
                <>
                  <div className="fh-summary-grid">
                    <div className="fh-stat">
                      <span>Recipients</span>
                      <strong>{remPreview.count}</strong>
                    </div>
                    <div className="fh-stat">
                      <span>Total outstanding</span>
                      <strong>{moneyText(remPreview.total_due)}</strong>
                    </div>
                  </div>
                  <div className="fh-table-wrap" tabIndex={0} role="region" aria-label="Reminder recipients preview">
                    <table className="fh-table">
                      <thead>
                        <tr>
                          <th scope="col">Student</th>
                          <th scope="col">ID</th>
                          <th scope="col">Class</th>
                          <th scope="col">Fee</th>
                          <th scope="col">Due date</th>
                          <th scope="col">Days overdue</th>
                          <th scope="col">Balance</th>
                        </tr>
                      </thead>
                      <tbody>
                        {remPreview.rows.map((r) => (
                          <tr key={r.invoice_id}>
                            <td>{r.student_name}</td>
                            <td>{r.student_code}</td>
                            <td>{r.class_name || "—"}</td>
                            <td>{r.title}</td>
                            <td>{r.due_date}</td>
                            <td>{r.days_overdue}</td>
                            <td><strong>{moneyText(r.amount_due)}</strong></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )
            ) : (
              <p className="muted small">Choose the overdue period and preview the matching students.</p>
            )}
          </div>
        </section>
      )}

      {activeTab === "voucher" && (
        <section className="card" role="tabpanel" aria-labelledby="fh-tab-voucher">
          <div className="fh-section-head">
            <div>
              <h3>Voucher draft</h3>
              <p className="fh-subtext">
                Debit and credit are balanced by code. Nothing is posted to the ledger.
              </p>
            </div>
          </div>
          <form className="fh-form-grid" onSubmit={createVoucher}>
            <label>
              Voucher type
              <select
                value={voucherType}
                onChange={(e) => setVoucherType(e.target.value as "PV" | "JV" | "RV" | "CV")}
              >
                <option value="PV">Payment (PV)</option>
                <option value="JV">Journal (JV)</option>
                <option value="RV">Receipt (RV)</option>
                <option value="CV">Contra (CV)</option>
              </select>
            </label>
            <label>
              Amount (Rs)
              <input
                type="number"
                min="0.01"
                step="0.01"
                required
                value={voucherAmount}
                onChange={(e) => setVoucherAmount(e.target.value)}
              />
            </label>
            <label>
              Debit account
              <input
                type="text"
                required
                value={voucherDebit}
                onChange={(e) => setVoucherDebit(e.target.value)}
              />
            </label>
            <label>
              Credit account
              <input
                type="text"
                required
                value={voucherCredit}
                onChange={(e) => setVoucherCredit(e.target.value)}
              />
            </label>
            <label>
              Transaction date
              <input
                type="date"
                value={voucherDate}
                onChange={(e) => setVoucherDate(e.target.value)}
              />
            </label>
            <label>
              Narration
              <input
                type="text"
                required
                value={voucherNarration}
                onChange={(e) => setVoucherNarration(e.target.value)}
              />
            </label>
            <div className="fh-form-wide">
              <button type="submit" disabled={voucherBusy}>
                {voucherBusy ? "Creating…" : "Create voucher draft"}
              </button>
            </div>
          </form>
          <div className="fh-result">
            <ErrorBanner error={voucherError} />
            {voucherResult && <DraftResultCard result={voucherResult} />}
          </div>
        </section>
      )}

      {activeTab === "bank" && (
        <section className="card" role="tabpanel" aria-labelledby="fh-tab-bank">
          <div className="fh-section-head">
            <div>
              <h3>Bank match suggestions</h3>
              <p className="fh-subtext">
                Matches are suggestions only. Review every line before confirming anything.
              </p>
            </div>
          </div>
          <form className="fh-form-grid" onSubmit={createBankMatch}>
            <label className="fh-form-wide">
              Review note
              <input
                type="text"
                value={bankNote}
                onChange={(e) => setBankNote(e.target.value)}
              />
            </label>
            <div className="fh-form-wide">
              <button type="submit" disabled={bankBusy}>
                {bankBusy ? "Matching…" : "Generate match draft"}
              </button>
            </div>
          </form>
          <div className="fh-result">
            <ErrorBanner error={bankError} />
            {bankResult ? (
              <>
                <div className="fh-summary-grid">
                  <div className="fh-stat">
                    <span>Suggested matches</span>
                    <strong>{bankMatches.length}</strong>
                  </div>
                  <div className="fh-stat">
                    <span>Needs review</span>
                    <strong>{bankMissing.length}</strong>
                  </div>
                </div>
                <h4>Suggested matches</h4>
                {bankMatches.length > 0 ? (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th scope="col">Bank line</th>
                          <th scope="col">Payment</th>
                          <th scope="col">Amount</th>
                          <th scope="col">Confidence</th>
                          <th scope="col">Reason</th>
                        </tr>
                      </thead>
                      <tbody>
                        {bankMatches.map((m, i) => (
                          <tr key={i}>
                            <td>{String(m.bank_id ?? "")}</td>
                            <td>{String(m.payment_id ?? "")}</td>
                            <td>{moneyText(m.amount)}</td>
                            <td>{Math.round(Number(m.confidence ?? 0) * 100)}%</td>
                            <td>{String(m.why ?? "")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="muted small">None.</p>
                )}
                <h4>Unmatched bank lines</h4>
                {bankMissing.length > 0 ? (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th scope="col">Bank line</th>
                          <th scope="col">Amount</th>
                          <th scope="col">Description</th>
                          <th scope="col">Next step</th>
                        </tr>
                      </thead>
                      <tbody>
                        {bankMissing.map((m, i) => (
                          <tr key={i}>
                            <td>{String(m.bank_id ?? "")}</td>
                            <td>{moneyText(m.amount)}</td>
                            <td>{String(m.description || "—")}</td>
                            <td>{String(m.suggestion ?? "")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="muted small">None.</p>
                )}
                <DraftResultCard result={bankResult} />
              </>
            ) : (
              <p className="muted small">
                Generate a draft to compare bank lines with recorded fee payments.
              </p>
            )}
          </div>
        </section>
      )}

      {activeTab === "payroll" && (
        <section className="card" role="tabpanel" aria-labelledby="fh-tab-payroll">
          <div className="fh-section-head">
            <div>
              <h3>Payroll preflight</h3>
              <p className="fh-subtext">
                Check active staff salaries and approved unpaid leave. This does not create or post payroll.
              </p>
            </div>
          </div>
          <form className="fh-form-grid" onSubmit={runPayroll}>
            <label>
              Payroll month
              <input
                type="month"
                required
                value={payrollMonth}
                onChange={(e) => setPayrollMonth(e.target.value)}
              />
            </label>
            <div>
              <button type="submit" disabled={payrollBusy}>
                {payrollBusy ? "Checking…" : "Run payroll check"}
              </button>
            </div>
          </form>
          <div className="fh-result">
            <ErrorBanner error={payrollError} />
            {payrollResult ? (
              <>
                <div className="fh-summary-grid">
                  <div className="fh-stat">
                    <span>Payroll month</span>
                    <strong>{payrollResult.month}</strong>
                  </div>
                  <div className="fh-stat">
                    <span>Active staff</span>
                    <strong>{payrollResult.staff_count}</strong>
                  </div>
                  <div className="fh-stat">
                    <span>Items to review</span>
                    <strong>{payrollResult.issue_count}</strong>
                  </div>
                  <div className="fh-stat">
                    <span>Estimated total</span>
                    <strong>{moneyText(payrollResult.total)}</strong>
                  </div>
                </div>
                <p>{payrollResult.message}</p>
                {payrollResult.issues.length > 0 ? (
                  <>
                    <h4>Flagged items</h4>
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th scope="col">Staff ID</th>
                            <th scope="col">Issue</th>
                            <th scope="col">Days</th>
                          </tr>
                        </thead>
                        <tbody>
                          {payrollResult.issues.map((issue, i) => (
                            <tr key={i}>
                              <td>{issue.staff_id}</td>
                              <td>{humanize(issue.issue)}</td>
                              <td>{issue.days ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                ) : (
                  <p className="muted small">No payroll exceptions were found.</p>
                )}
                <details>
                  <summary>Calculation notes by staff</summary>
                  <ul className="fh-worked">
                    {payrollResult.worked_out.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                </details>
              </>
            ) : (
              <p className="muted small">Choose a month to review payroll readiness.</p>
            )}
          </div>
        </section>
      )}

      {activeTab === "cover" && (
        <section className="card" role="tabpanel" aria-labelledby="fh-tab-cover">
          <div className="fh-section-head">
            <div>
              <h3>Leave cover suggestion</h3>
              <p className="fh-subtext">
                Suggest a teacher cover plan. The leave request and timetable are not changed.
              </p>
            </div>
          </div>
          <form className="fh-form-grid" onSubmit={createLeaveCover}>
            <label>
              Staff member on leave
              <input
                type="text"
                required
                placeholder="e.g. Sunita Karki"
                value={coverStaff}
                onChange={(e) => setCoverStaff(e.target.value)}
              />
            </label>
            <label>
              Days
              <input
                type="number"
                min="1"
                max="30"
                required
                value={coverDays}
                onChange={(e) => setCoverDays(e.target.value)}
              />
            </label>
            <label>
              Leave type
              <select
                value={coverType}
                onChange={(e) =>
                  setCoverType(e.target.value as "casual" | "sick" | "annual" | "unpaid" | "other")
                }
              >
                <option value="casual">Casual</option>
                <option value="sick">Sick</option>
                <option value="annual">Annual</option>
                <option value="unpaid">Unpaid</option>
                <option value="other">Other</option>
              </select>
            </label>
            <div>
              <button type="submit" disabled={coverBusy}>
                {coverBusy ? "Creating…" : "Create cover draft"}
              </button>
            </div>
          </form>
          <div className="fh-result">
            <ErrorBanner error={coverError} />
            {coverResult && <DraftResultCard result={coverResult} />}
          </div>
        </section>
      )}

      <div className="fh-grid">
        <div className="fh-col">
          <section className="card">
            <div className="fh-section-head">
              <div>
                <h3>Ask Finance &amp; HR assistant</h3>
                <p className="fh-subtext">
                  Numbers are worked out by code; requests go through the shared AI gateway.
                </p>
              </div>
            </div>
            <div className="chips" style={{ marginBottom: 10 }}>
              {QUICK_CHIPS.map((c) => (
                <button
                  key={c}
                  type="button"
                  className="chip"
                  disabled={askBusy}
                  onClick={() => void runAsk(c)}
                >
                  {c}
                </button>
              ))}
            </div>
            <label>
              Question
              <textarea
                rows={3}
                value={question}
                placeholder="Ask about fees, reminders, vouchers, bank match, payroll or leave cover…"
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    void runAsk();
                  }
                }}
              />
            </label>
            <div className="actions" style={{ marginTop: 10 }}>
              <button type="button" disabled={askBusy || !question.trim()} onClick={() => void runAsk()}>
                {askBusy ? "Working…" : "Ask"}
              </button>
              <button type="button" className="secondary" onClick={refreshDrafts}>
                Refresh drafts
              </button>
            </div>
            <div style={{ marginTop: 10, display: "grid", gap: 8 }}>
              <ErrorBanner error={askError || queueError} />
              <Notice>{notice}</Notice>
            </div>
          </section>

          <section className="card">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <h3>Assistant reply</h3>
              {askReply && <span className="badge">{askReply.kind}</span>}
            </div>
            <div className={`fh-reply ${askReply ? `kind-${askReply.kind}` : "muted"}`}>
              {askBusy
                ? "Working…"
                : askReply
                  ? askReply.answer
                  : "Try a chip above, or type a question."}
            </div>
            {askReply && askReply.worked_out.length > 0 && (
              <ul className="fh-worked">
                {askReply.worked_out.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
            )}
            {askReply && (
              <p className="muted small" style={{ marginTop: 10, marginBottom: 0 }}>
                {askReply.tool_key} · route {askReply.route}
                {askReply.request_id ? ` · ${askReply.request_id}` : ""}
              </p>
            )}
          </section>
        </div>

        <section className="card">
          <div className="row-between" style={{ marginBottom: 12 }}>
            <h3>Drafts waiting for a person</h3>
            <span className="badge">{drafts.data?.length ?? 0}</span>
          </div>
          <ErrorBanner error={drafts.error} onRetry={drafts.reload} />
          {drafts.loading && !drafts.data ? (
            <div className="fh-draft-list">
              <Skeleton className="card-skeleton" />
              <Skeleton className="card-skeleton" />
            </div>
          ) : !drafts.data?.length ? (
            <EmptyState title="No drafts yet">
              Create a fee reminder, voucher, bank match or leave cover draft to review it here.
            </EmptyState>
          ) : (
            <div className="fh-draft-list">
              {drafts.data.map((d) => {
                const isOwnDraft = Boolean(d.created_by && d.created_by === me.id);
                const busyApprove = reviewingId === `${d.id}:approve`;
                const busyReject = reviewingId === `${d.id}:reject`;
                return (
                  <article key={d.id} className={`fh-draft status-${d.status}`}>
                    <div className="row-between">
                      <strong>{DRAFT_LABELS[d.draft_type] ?? humanize(d.draft_type)}</strong>
                      <span className={`badge status-badge-${d.status}`}>{d.status}</span>
                    </div>
                    <p className="fh-draft-totals">{prettyTotals(d.computed_totals)}</p>
                    <details>
                      <summary>Review contents</summary>
                      <pre>{JSON.stringify(d.content ?? {}, null, 2)}</pre>
                    </details>
                    {d.status === "draft" ? (
                      <div className="actions">
                        <button
                          type="button"
                          disabled={isOwnDraft || reviewingId !== null}
                          title={isOwnDraft ? "A second person must approve your draft" : undefined}
                          onClick={() => void reviewDraft(d.id, "approve")}
                        >
                          {busyApprove ? "Saving…" : "Agree"}
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          disabled={reviewingId !== null}
                          onClick={() => void reviewDraft(d.id, "reject")}
                        >
                          {busyReject ? "Saving…" : "Reject"}
                        </button>
                        {isOwnDraft && (
                          <span className="muted small">Needs a second person to approve</span>
                        )}
                      </div>
                    ) : (
                      <p className="muted small" style={{ margin: 0 }}>
                        Reviewed{d.review_note ? `: ${d.review_note}` : ""}
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
