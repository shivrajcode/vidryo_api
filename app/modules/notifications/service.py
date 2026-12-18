"""Business logic for notifications (owner: Samir).

Rules:
- Always filter queries by user.school_id.
- Numbers (totals, averages, counts) are computed here in code, never by AI.
- Every AI call must be logged to the ai_requests table.
"""
