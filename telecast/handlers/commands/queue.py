# Copyright (C) @itsSmartDev

from pyrogram import Client
from pyrogram.types import Message

import telecast.ui.progress as progress
from telecast.db import db
from telecast.services.queue import queue_manager
from telecast.utils.permissions import permission_checker
from telecast.ui.keyboards import keyboards
from telecast.ui.messages import messages
from telecast.utils.rich import show_now_playing


async def clearplaylist_command(client: Client, message: Message):
    from pyrogram.enums import ChatType

    if message.chat.type == ChatType.PRIVATE:
        me = await client.get_me()
        await message.reply_text(
            messages.dm_not_allowed(),
            reply_markup=keyboards.start_menu(me.username)
        )
        return

    if not await permission_checker.check_admin(client, message, require_admin=True):
        return

    queue = await queue_manager.get_queue(message.chat.id)

    if not queue:
        await message.reply_text("❌ **Your playlist is already empty.**")
        return

    if len(queue) == 1:
        await message.reply_text("❌ **No upcoming tracks to clear. Only the current track is playing.**")
        return

    in_memory_cleared = len(queue) - 1
    playlist_state = queue_manager.get_playlist_state(message.chat.id)
    unloaded_tracks = 0
    if playlist_state:
        unloaded_tracks = max(0, playlist_state.get('total', 0) - playlist_state.get('fetched', 0))
    tracks_cleared = in_memory_cleared + unloaded_tracks
    status_msg = await message.reply_text("🗑️ **Clearing playlist...**")
    success = await queue_manager.clear_upcoming_tracks(message.chat.id)

    if success:
        updater = progress.progress_updater
        if updater:
            message_id = updater.current_message_ids.get(message.chat.id)
            if message_id:
                updater.schedule_body_refresh(message.chat.id, message_id)
        await status_msg.edit_text(f"✅ **Removed {tracks_cleared} upcoming track(s).**")
    else:
        await status_msg.edit_text("❌ **Failed to clear playlist**")


async def playlist_command(client: Client, message: Message, player):
    from pyrogram.enums import ChatType

    if message.chat.type == ChatType.PRIVATE:
        me = await client.get_me()
        await message.reply_text(
            messages.dm_not_allowed(),
            reply_markup=keyboards.start_menu(me.username)
        )
        return

    queue = await queue_manager.get_queue(message.chat.id)
    if queue:
        current = queue[0]
        is_paused = await player.is_paused(message.chat.id)
        current_time = await player.get_current_time(message.chat.id)
        total_time = int(current.get('duration', 0))
        settings = await db.get_chat_settings(message.chat.id)
        loop_mode = settings.get('loop_mode', 'off')
        playlist_state = queue_manager.get_playlist_state(message.chat.id)
        playlist_unfetched = (playlist_state['total'] - playlist_state['fetched']) if playlist_state else 0
        msg = await show_now_playing(
            client, message.chat.id, current, queue, playlist_unfetched,
            keyboards.player_controls(message.chat.id, is_paused, current_time, total_time, current.get('is_live', False), loop_mode, len(queue), settings.get('autoplay', False)),
            reply_to=message,
        )
        player.set_playlist_reply(message.chat.id, message.id)
        player.set_now_playing_message(message.chat.id, msg.id)
        import telecast.ui.progress as ui_progress_updater
        if ui_progress_updater.progress_updater:
            ui_progress_updater.progress_updater.start_updates(message.chat.id, msg.id)
    else:
        await message.reply_text("📄 **Your playlist is currently empty.**")
