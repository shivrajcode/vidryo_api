"""Recipient and school scoping for in-app notifications."""

from fastapi import HTTPException


def visible(query, user):
    if not user.school_id:
        raise HTTPException(403, "School account required")
    return (
        query.eq("school_id", str(user.school_id))
        .eq("recipient_profile_id", str(user.id))
        .eq("channel", "in_app")
        .neq("status", "cancelled")
    )
