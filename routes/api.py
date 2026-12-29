from __future__ import annotations

from datetime import datetime
from math import isfinite

from flask import Blueprint, jsonify, request, session
from flask_login import current_user

from config import Config
from extensions import limiter
from models import db
from models.profile import Profile
from models.spend_log import SpendLog
from routes import (
    add_guest_spend_log,
    get_guest_spend_logs,
    current_week_start,
    get_onboarding_data,
    login_or_guest_required,
    persist_profile_for_user,
    safe_float,
    sanitize,
    sanitize_choice_list,
    update_onboarding_data,
    validate_input,
)
from routes.finance import build_export_summary, build_finance_payload
from routes.planner import build_commute_plans
from services import ai_service

api_bp = Blueprint("api", __name__)
CHAT_HISTORY_SESSION_KEY = "chat_history"
MAX_CHAT_HISTORY_MESSAGES = 12


def _normalize_chat_message(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _get_chat_history() -> list[dict[str, str]]:
    raw_history = session.get(CHAT_HISTORY_SESSION_KEY, [])
    if not isinstance(raw_history, list):
        return []

    history: list[dict[str, str]] = []
    for item in raw_history[-MAX_CHAT_HISTORY_MESSAGES:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = str(item.get("content", "")).strip()
        if role in {"user", "assistant"} and content:
            history.append({"role": role, "content": content[:1000]})
    return history


def _save_chat_history(user_message: str, assistant_reply: str) -> None:
    history = _get_chat_history()
    history.extend(
        [
            {"role": "user", "content": user_message[:1000]},
            {"role": "assistant", "content": assistant_reply[:1000]},
        ]
    )
    session[CHAT_HISTORY_SESSION_KEY] = history[-MAX_CHAT_HISTORY_MESSAGES:]
    session.modified = True


@api_bp.route("/api/ping")
def ping():
    return jsonify({"status": "ok"})


@api_bp.route("/api/chat", methods=["POST"])
@login_or_guest_required
@limiter.limit("10 per minute")
def chat():
    payload = request.get_json(silent=True) or {}
    user_message = _normalize_chat_message(payload.get("message", ""))
    error = validate_input(user_message, 500, "Message")
    if error:
        return jsonify({"ok": False, "error": error}), 400
    if not user_message:
        return {"reply": "What would you like to know about your commute?", "source": "system"}, 200

    context = {
        "home": "unknown",
        "school": "unknown",
        "budget": Config.DEFAULT_WEEKLY_BUDGET,
        "methods": ["subway"],
        "days_per_week": 4,
    }

    if current_user.is_authenticated:
        profile = Profile.query.filter_by(user_id=current_user.id).first()
        if profile:
            context.update(
                {
                    "home": profile.home_address or "unknown",
                    "school": profile.school_name or profile.school_address or "unknown",
                    "budget": float(profile.weekly_budget or Config.DEFAULT_WEEKLY_BUDGET),
                    "methods": profile.transport_modes or ["subway"],
                    "days_per_week": int(profile.days_per_week or 4),
                }
            )
    else:
        guest_profile = get_onboarding_data()
        context.update(
            {
                "home": guest_profile.get("home_address") or "unknown",
                "school": guest_profile.get("school_name") or guest_profile.get("school_address") or "unknown",
                "budget": float(guest_profile.get("weekly_budget") or Config.DEFAULT_WEEKLY_BUDGET),
                "methods": guest_profile.get("transport_modes") or ["subway"],
                "days_per_week": int(guest_profile.get("days_per_week") or 4),
            }
        )

    history = _get_chat_history()
    result = ai_service.get_chat_reply(user_message, context, history=history)
    reply = result.get("reply") or "I couldn't get a response right now."
    source = result.get("source", "error")
    if source == "openai":
        _save_chat_history(user_message, reply)
    return {"reply": reply, "source": source}, 200


@api_bp.route("/api/budget", methods=["POST"])
@login_or_guest_required
def update_budget():
    payload = request.get_json(silent=True) or {}
    budget = safe_float(payload.get("weekly_budget"), float(get_onboarding_data().get("weekly_budget") or Config.DEFAULT_WEEKLY_BUDGET), minimum=10.0, maximum=300.0)
    updates = {
        "weekly_budget": budget,
        "budget_alert_50": bool(payload.get("budget_alert_50", True)),
        "budget_alert_80": bool(payload.get("budget_alert_80", True)),
    }
    data = update_onboarding_data(updates)
    if current_user.is_authenticated:
        persist_profile_for_user(current_user, data)
    finance = build_finance_payload(data)
    return jsonify({"ok": True, "budget": budget, "finance": finance})


@api_bp.route("/api/spend-log", methods=["POST"])
@login_or_guest_required
def add_spend_log():
    payload = request.get_json(silent=True) or {}
    amount = safe_float(payload.get("amount"), 0.0, minimum=0.0, maximum=500.0)
    modes = sanitize_choice_list([payload.get("transport_mode", "subway")], allowed={"subway", "bus", "bike", "car", "walking"}, max_items=1, normalize="lower")
    mode = modes[0] if modes else "subway"
    notes = sanitize(payload.get("notes", ""))
    error = validate_input(notes, 255, "Notes")
    if error:
        return jsonify({"ok": False, "error": error}), 400

    week_start = current_week_start()

    if current_user.is_authenticated:
        log = SpendLog(
            user_id=current_user.id,
            week_start_date=week_start,
            amount_spent=amount,
            transport_mode=mode,
            notes=notes,
        )
        db.session.add(log)
        db.session.commit()
    else:
        add_guest_spend_log(
            {
                "week_start_date": week_start.isoformat(),
                "amount_spent": amount,
                "transport_mode": mode,
                "notes": notes,
                "created_at": datetime.utcnow().isoformat(),
            }
        )

    finance = build_finance_payload(get_onboarding_data())
    return jsonify({"ok": True, "finance": finance})


@api_bp.route("/api/export")
@login_or_guest_required
def export_summary():
    profile = get_onboarding_data()
    finance = build_finance_payload(profile)
    return jsonify({"text": build_export_summary(profile, finance)})


@api_bp.route("/api/budget/add", methods=["POST"])
@login_or_guest_required
def budget_add():
    payload = request.get_json(silent=True) or {}
    try:
        amount = float(payload.get("amount"))
    except (ValueError, TypeError, AttributeError, OverflowError):
        amount = 0
    if not isfinite(amount) or not 0 < amount < 10000:
        return {"ok": False, "error": "Enter a positive amount below $10,000."}, 400
    modes = get_onboarding_data().get("transport_modes") or ["subway"]
    entry = dict(
        amount_spent=amount,
        week_start_date=current_week_start(),
        transport_mode=modes[0],
        notes="Dashboard budget bar",
        created_at=datetime.utcnow(),
    )
    if current_user.is_authenticated:
        db.session.add(SpendLog(user_id=current_user.id, **entry))
        db.session.commit()
    else:
        entry["week_start_date"] = entry["week_start_date"].isoformat()
        entry["created_at"] = entry["created_at"].isoformat()
        add_guest_spend_log(entry)
    return _budget_result()


def _budget_result():
    finance = build_finance_payload(get_onboarding_data())
    return {"ok": True, "spent": finance["metrics"]["week"]}


@api_bp.route("/api/budget/reset", methods=["POST"])
@login_or_guest_required
def budget_reset():
    week = current_week_start()
    if current_user.is_authenticated:
        SpendLog.query.filter_by(user_id=current_user.id, week_start_date=week).delete()
        db.session.commit()
    else:
        session["guest_spend_logs"] = [
            log for log in get_guest_spend_logs() if log["week_start_date"] != week.isoformat()
        ]
    return _budget_result()


@api_bp.route("/api/budget/delete-last", methods=["POST"])
@login_or_guest_required
def budget_delete_last():
    week = current_week_start()
    if current_user.is_authenticated:
        last = SpendLog.query.filter_by(
            user_id=current_user.id, week_start_date=week
        ).order_by(SpendLog.created_at.desc(), SpendLog.id.desc()).first()
        if last:
            db.session.delete(last)
            db.session.commit()
    else:
        logs = get_guest_spend_logs()
        if logs and logs[-1]["week_start_date"] == week.isoformat():
            session["guest_spend_logs"] = logs[:-1]
    return _budget_result()


@api_bp.route("/health")
@limiter.exempt
def health():
    return {"status": "ok", "app": "CommuteSmart", "version": "1.0"}, 200
