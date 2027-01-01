import { errorMessage } from "./format";

// Supabase Auth error codes → what the person should do next.
const MESSAGES: Record<string, string> = {
  invalid_credentials: "Email or password is wrong. Check both and try again.",
  email_not_confirmed: "Confirm your email first. Open the link we sent you, then sign in.",
  user_already_exists: "This email already has an account. Sign in instead.",
  email_exists: "This email already has an account. Sign in instead.",
  weak_password: "That password is too easy to guess. Use a longer one with letters and numbers.",
  same_password: "That is your current password. Choose a different one.",
  email_address_invalid: "That email address is not accepted. Check it for typos.",
  email_address_not_authorized: "We can't send email to this address yet. Ask the Vidyro team to add you.",
  over_email_send_rate_limit: "Too many emails were sent just now. Wait a while, then try again.",
  over_request_rate_limit: "Too many tries. Wait a few minutes, then try again.",
  signup_disabled: "New accounts are closed right now. Ask the Vidyro team to add you.",
};

export function authErrorMessage(err: unknown) {
  const code = (err as { code?: string } | null)?.code;
  return (code && MESSAGES[code]) || errorMessage(err);
}
