# Copyright (C) @itsSmartDev

from pyrogram import Client
from pyrogram.types import CallbackQuery

from telecast.db import db
from telecast.core.logging import logger
from telecast.services.pending_join import pending_joins
from telecast.services.queue import queue_manager
from telecast.utils.auto_join import auto_join_handler, PENDING_TITLE
from telecast.utils.permissions import permission_checker
from telecast.utils.rich import edit_or_resend_text

EXPIRED = "This request expired. Send /play again."
JOIN_FAILED = "❌ Couldn't join. Check the message above."


async def handle(client: Client, callback_query: CallbackQuery, player, user_client: Client = None):
    message = callback_query.message
    chat_id = message.chat.id
    user_id = callback_query.from_user.id

    request = pending_joins.peek(chat_id)
    if not request:
        await callback_query.answer(EXPIRED, show_alert=True)
        return

    if not (
        user_id == request.requester_id
        or await permission_checker.is_admin(client, chat_id, user_id)
        or await db.is_vc_admin(chat_id, user_id)
    ):
        await callback_query.answer("❌ Admin only", show_alert=True)
        return

    # Claiming is synchronous, so only one of several concurrent taps gets the request.
    request = pending_joins.claim(chat_id)
    if not request:
        await callback_query.answer("▶️ Already starting…")
        return

    try:
        joined, join_error = await auto_join_handler.ensure_user_in_chat(
            client, user_client or player.tgcalls.client, chat_id
        )
    except Exception as e:
        logger.error(f"Join check from Play button failed in {chat_id}: {e}")
        pending_joins.restore(chat_id, request)
        await callback_query.answer(JOIN_FAILED, show_alert=True)
        return

    if not joined:
        pending_joins.restore(chat_id, request)
        if join_error and PENDING_TITLE in join_error:
            await callback_query.answer("Approve the assistant first", show_alert=True)
            return
        await callback_query.answer(JOIN_FAILED, show_alert=True)
        if join_error:
            player.set_now_playing_message(chat_id, message.id)
            await player._notify_join_failure(chat_id, join_error)
        return

    # Answer before playback: joining the call can outlast Telegram's callback window.
    await callback_query.answer("▶️ Starting…")

    for track in request.tracks:
        await queue_manager.add_track(chat_id, track)
    if request.playlist_state:
        queue_manager.playlist_states[chat_id] = request.playlist_state

    if await player.is_playing(chat_id):
        await edit_or_resend_text(message, "✅ Added to queue.", None)
        return

    # The player deletes this message and posts its controls in its place.
    player.set_now_playing_message(chat_id, message.id)
    current = await queue_manager.get_current_track(chat_id)
    if current:
        await player.play(chat_id, current)
