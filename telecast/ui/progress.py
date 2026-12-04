# Copyright (C) @itsSmartDev

import asyncio
from typing import Dict
from pyrogram import Client
from pyrogram.errors import MessageIdInvalid, MessageNotModified, FloodWait
from telecast.ui.keyboards import keyboards
from telecast.core.logging import logger
from telecast.utils.rich import show_now_playing

class ProgressUpdater:
    def __init__(self, client: Client, player):
        self.client = client
        self.player = player
        self.update_tasks: Dict[int, asyncio.Task] = {}
        self.current_message_ids: Dict[int, int] = {}
        self.queue_selections: Dict[int, tuple[str, bool]] = {}
        self.pending_body_refreshes: set[int] = set()

    def schedule_body_refresh(self, chat_id: int, message_id: int):
        if self.current_message_ids.get(chat_id) == message_id:
            self.pending_body_refreshes.add(chat_id)

    async def refresh(self, chat_id: int, message_id: int, *, controls_only=False):
        from telecast.services.queue import queue_manager
        from telecast.db import db

        current = await self.player.get_current_track(chat_id)
        if not current:
            return
        queue = await queue_manager.get_queue(chat_id)
        playlist_state = queue_manager.get_playlist_state(chat_id)
        remaining = (playlist_state['total'] - playlist_state['fetched']) if playlist_state else 0
        settings = await db.get_chat_settings(chat_id)
        markup = keyboards.player_controls(
            chat_id, await self.player.is_paused(chat_id), await self.player.get_current_time(chat_id),
            int(current.get('duration', 0)), current.get('is_live', False),
            settings.get('loop_mode', 'off'), len(queue), settings.get('autoplay', False),
        )
        if self.current_message_ids.get(chat_id) != message_id:
            return
        if controls_only and chat_id not in self.pending_body_refreshes:
            await self.client.edit_message_reply_markup(chat_id, message_id, reply_markup=markup)
            return
        selected_id, choosing_position = self.queue_selections.get(chat_id, (None, False))
        await show_now_playing(
            self.client, chat_id, current, queue, remaining, markup, message_id=message_id,
            selected_id=selected_id, choosing_position=choosing_position,
        )
        if self.current_message_ids.get(chat_id) == message_id:
            self.pending_body_refreshes.discard(chat_id)

    async def _update_loop(self, chat_id: int, message_id: int):
        try:
            logger.info(f"Started progress updater for chat {chat_id}")

            while True:
                try:
                    await asyncio.sleep(30)

                    if self.current_message_ids.get(chat_id) != message_id:
                        logger.info(f"Progress updater for message {message_id} superseded in {chat_id}, stopping")
                        break

                    if not await self.player.is_playing(chat_id):
                        logger.info(f"Stopping progress updater for {chat_id} - not playing")
                        break

                    try:
                        await self.refresh(chat_id, message_id, controls_only=True)
                    except MessageNotModified:
                        pass
                    except FloodWait as e:
                        logger.warning(f"FloodWait in {chat_id}: waiting {e.value}s")
                        await asyncio.sleep(e.value)
                    except MessageIdInvalid:
                        logger.warning(f"Message {message_id} no longer exists in {chat_id}, stopping updater")
                        break
                    except Exception as e:
                        logger.error(f"Failed to edit progress message in {chat_id}: {e}")

                except asyncio.CancelledError:
                    logger.info(f"Progress updater cancelled for {chat_id}")
                    break
                except Exception as e:
                    logger.error(f"Error in progress update loop for {chat_id}: {e}")
                    await asyncio.sleep(10)

        except Exception as e:
            logger.error(f"Progress updater crashed for {chat_id}: {e}")
        finally:
            logger.info(f"Progress updater stopped for {chat_id}")

    def start_updates(self, chat_id: int, message_id: int):
        if self.current_message_ids.get(chat_id) != message_id:
            self.queue_selections.pop(chat_id, None)
            self.pending_body_refreshes.discard(chat_id)
        self.current_message_ids[chat_id] = message_id
        if chat_id in self.update_tasks:
            task = self.update_tasks[chat_id]
            if not task.done():
                task.cancel()
            del self.update_tasks[chat_id]
        task = asyncio.create_task(self._update_loop(chat_id, message_id))
        self.update_tasks[chat_id] = task
        logger.info(f"Created progress update task for {chat_id} with message {message_id}")

    def stop_updates(self, chat_id: int):
        self.current_message_ids.pop(chat_id, None)
        self.queue_selections.pop(chat_id, None)
        self.pending_body_refreshes.discard(chat_id)
        if chat_id in self.update_tasks:
            task = self.update_tasks[chat_id]
            if not task.done():
                task.cancel()
            del self.update_tasks[chat_id]
            logger.info(f"Stopped progress updates for {chat_id}")

    def stop_all_updates(self):
        for chat_id in list(self.update_tasks.keys()):
            self.stop_updates(chat_id)

progress_updater = None
