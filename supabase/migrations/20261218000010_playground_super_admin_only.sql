-- The AI playground is a test console for the gateway, not a school feature.
-- Only super_admin may use it (super_admin is always allowed in code), so remove
-- the school_admin and teacher grants added in 20261214000008_ai_gateway.sql.
-- Teachers and school admins still use the gateway through their own tools,
-- e.g. report_card_comment.

delete from public.ai_role_permissions
where tool_key = 'ai_playground'
  and role in ('school_admin', 'teacher');
