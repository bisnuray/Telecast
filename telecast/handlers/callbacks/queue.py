# Copyright (C) @itsSmartDev

from pyrogram.enums import ButtonStyle, ParseMode
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import telecast.ui.progress as progress
from telecast.services.queue import queue_manager
from telecast.services.playlist import playlist_manager
from telecast.ui.keyboards import keyboards
from telecast.ui.messages import messages


async def _handle_position(callback_query, player):
    message = callback_query.message
    chat_id = message.chat.id
    _, action, *args = callback_query.data.split(":")
    updater = progress.progress_updater
    if not updater or updater.current_message_ids.get(chat_id) != message.id:
        await callback_query.answer("Open the latest playlist to move a track.", show_alert=True)
        return

    if action == "cancel_move":
        updater.queue_selections.pop(chat_id, None)
        await callback_query.answer()
    else:
        entry_id = args[0]
        if action in ("select", "move"):
            queue = await queue_manager.get_queue(chat_id)
            available = any(track.get('_queue_id') == entry_id for track in queue[1:])
            if available:
                updater.queue_selections[chat_id] = (entry_id, action == "move")
                await callback_query.answer()
            else:
                updater.queue_selections.pop(chat_id, None)
                await callback_query.answer("This track is no longer upcoming.")
        else:
            destination_id = args[1] if action == "place" else None
            moved = await player.move_queued_track(chat_id, entry_id, destination_id)
            updater.queue_selections.pop(chat_id, None)
            if not moved:
                await callback_query.answer("The queue changed. Select a track again.")
            else:
                await callback_query.answer("Playing next" if action == "next" else "Track moved")

    await updater.refresh(chat_id, message.id)


async def _handle_removal(callback_query, player):
    message = callback_query.message
    chat_id = message.chat.id
    _, action, *args = callback_query.data.split(":")
    entry_id = args[0] if args else ""

    if action == "close":
        await callback_query.answer()
        await message.delete()
        return

    if action in ("close_current", "close_track"):
        queue = await queue_manager.get_queue(chat_id)
        current = action == "close_current"
        candidates = queue[:1] if current else queue[1:]
        track = next((track for track in candidates if track.get('_queue_id') == entry_id), None)
        if not track:
            await callback_query.answer("This track is no longer in that part of the queue.", show_alert=True)
            return

        await callback_query.answer()
        confirm_action = "drop_current" if current else "drop_track"
        title = track.get('title') or 'Unknown'
        prompt = "Remove the current track and advance playback?" if current else "Remove this track from the queue?"
        await message.reply_text(
            f"{prompt}\n\n{title}", parse_mode=ParseMode.DISABLED,
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("Remove", style=ButtonStyle.DANGER,
                                     callback_data=f"qedit:{confirm_action}:{entry_id}"),
                InlineKeyboardButton("Cancel", callback_data="qedit:close"),
            ]]),
        )
        return

    if action in ("drop_current", "drop_track"):
        current = action == "drop_current"
        if current:
            await callback_query.answer()
        removed = await player.remove_queued_track(chat_id, entry_id, current=current)
        if not current:
            await callback_query.answer("Track removed" if removed else "This track is no longer upcoming.")
        if not removed and current:
            await message.edit_text("This track is no longer playing.")
            return
        await message.delete()
        updater = progress.progress_updater
        message_id = player.get_now_playing_message(chat_id)
        if removed and not current and updater and message_id:
            await updater.refresh(chat_id, message_id)
        return

    await callback_query.answer("This button has expired.")


async def handle(client, callback_query, player, user_client, settings):
    data = callback_query.data
    message = callback_query.message
    chat_id = message.chat.id

    if data.startswith("qedit:"):
        action = data.split(":", 2)[1]
        if action in ("select", "move", "place", "next", "cancel_move"):
            await _handle_position(callback_query, player)
        else:
            await _handle_removal(callback_query, player)

    elif data.startswith("queue_"):
        queue = await queue_manager.get_queue(chat_id)
        await message.edit_text(
            messages.queue_list(queue),
            reply_markup=keyboards.queue_navigation(chat_id, 0, max(1, (len(queue) + 9) // 10))
        )

    elif data.startswith("qpage_"):
        parts = data.split("_")
        page = int(parts[1])

        queue = await queue_manager.get_queue(chat_id)
        total_pages = max(1, (len(queue) + 9) // 10)

        await message.edit_text(
            messages.queue_list(queue, page),
            reply_markup=keyboards.queue_navigation(chat_id, page, total_pages)
        )

    elif data.startswith("clearqueue_"):
        await queue_manager.clear_queue(chat_id)
        await callback_query.answer("🗑️ Queue cleared")
        await message.edit_text("Queue cleared")

    elif data.startswith("shuffle_"):
        await queue_manager.shuffle_queue(chat_id)
        await callback_query.answer("🔀 Queue shuffled")
        updater = progress.progress_updater
        if updater:
            updater.schedule_body_refresh(chat_id, message.id)

    elif data.startswith("loadpl_"):
        parts = data.split("_", 2)
        playlist_name = parts[1]

        playlist = await playlist_manager.load_playlist(chat_id, playlist_name)
        if playlist:
            await queue_manager.clear_queue(chat_id)
            for track in playlist.get('tracks', []):
                await queue_manager.add_track(chat_id, track)

            await callback_query.answer(f"✅ Loaded {playlist_name}")
        else:
            await callback_query.answer("❌ Failed to load", show_alert=True)

    elif data.startswith("delpl_"):
        parts = data.split("_", 2)
        playlist_name = parts[1]

        if await playlist_manager.delete_playlist(chat_id, playlist_name):
            await callback_query.answer(f"🗑️ Deleted {playlist_name}")

            playlists = await playlist_manager.list_playlists(chat_id)
            await message.edit_reply_markup(keyboards.playlist_menu(chat_id, playlists))
        else:
            await callback_query.answer("❌ Failed to delete", show_alert=True)
