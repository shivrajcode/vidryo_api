export type Role =
  | "super_admin"
  | "school_admin"
  | "teacher"
  | "staff"
  | "accountant"
  | "parent"
  | "student";

export interface Me {
  id: string;
  school_id: string | null;
  school_name: string | null;
  role: Role;
  full_name: string;
  preferred_language: string;
}

export interface SchoolChoice {
  id: string;
  name: string;
  code: string;
  address: string | null;
}

export interface PublicConfig {
  supabase_url: string;
  supabase_publishable_key: string;
  demo?: { password: string; accounts: { email: string; label: string; role: Role; school_code: string | null }[] };
}

export interface SchoolUsage {
  school_id: string;
  school_name: string;
  school_code: string;
  state: "ok" | "warning" | "over_limit";
  hard_block: boolean;
  total_cost_usd: number | string;
  monthly_cost_limit_usd: number | string;
  monthly_request_limit: number;
  daily_request_limit: number;
  alert_threshold_pct: number;
  pct_cost_limit: number;
  pct_request_limit: number;
  pct_daily_limit: number;
  total_requests: number;
  ai_calls: number;
  today_ai_calls: number;
  rule_based_calls: number;
  no_ai_calls: number;
  blocked_requests: number;
  error_requests: number;
  input_tokens: number;
  output_tokens: number;
  avg_latency_ms: number | null;
}

export interface ToolUsage {
  tool_key: string;
  module: string;
  total_requests: number;
  ai_calls: number;
  blocked_requests: number;
  error_requests: number;
  input_tokens: number;
  output_tokens: number;
  total_cost_usd: number | string;
  avg_latency_ms: number | null;
}

export interface AiRequestRow {
  id?: string;
  created_at: string;
  role: string | null;
  tool_key: string | null;
  route: string;
  status: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | string;
  latency_ms: number | null;
  request_summary?: string | null;
  error_message?: string | null;
}

export interface AiTool {
  key: string;
  name: string;
  max_route: string;
}

export interface RunResult {
  text: string;
  route: string;
  model?: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | string;
  latency_ms: number;
  limit_warning?: boolean;
}

export interface ClassRow {
  id: string;
  label: string;
  academic_year: string;
}

export interface ExamRow {
  id: string;
  name: string;
  academic_year: string;
}

export interface Facts {
  average_percent: number;
  previous?: { trend: string; change_points: number; exam: string } | null;
  attendance?: { percent: number; days_attended: number; days_recorded: number } | null;
  homework?: { percent: number } | null;
  strongest_subjects?: string[];
  weakest_subjects?: string[];
  subjects?: { subject: string; marks: number; full_marks: number; percent: number }[];
}

export type CommentStatus = "draft" | "rejected" | "approved" | "printed";

export interface CommentRow {
  student_id: string;
  student_name: string;
  student_code: string;
  roll_no: number | null;
  comment_id: string | null;
  status: CommentStatus | null;
  ai_draft: string | null;
  final_text: string | null;
  facts: Facts | null;
  approved_at: string | null;
  printed_at: string | null;
}

export interface GenerateOut {
  generated: number;
  skipped: number;
  failed: number;
  items: { student_name: string; outcome: string; reason?: string }[];
}

export interface PrintOut {
  school_name: string;
  exam_name: string;
  academic_year: string;
  class_label: string;
  not_approved: number;
  items: {
    student_name: string;
    roll_no: number | null;
    student_code: string;
    comment: string;
    facts: Facts;
  }[];
}

export type AttendanceStatus = "present" | "absent" | "late" | "excused";

export interface AttendanceToday {
  date: string;
  is_holiday: boolean;
  classes: { id: string; label: string; academic_year: string; students: number; marked: number; present: number; absent: number }[];
}

export interface SchoolCounts {
  id: string;
  name: string;
  code: string;
  is_active: boolean;
  joined: string;
  students: number;
  classes: number;
  staff: number;
  logins: number;
}

export interface ChildSummary {
  student_id: string;
  full_name: string;
  class_label: string | null;
  attendance_percent: number | null;
  days_absent: number;
  days_marked: number;
  fees_outstanding: string | null;
  fees_next_due: string | null;
  homework: { title: string; subject: string | null; due: string }[];
  homework_due: number;
  next_exam: string | null;
  next_exam_date: string | null;
}
