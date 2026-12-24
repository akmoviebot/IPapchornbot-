import time
import asyncio
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove
from database.users_chats_db import db
from info import ADMINS
from utils import users_broadcast, groups_broadcast, temp, get_readable_time

lock = asyncio.Lock()


@Client.on_callback_query(filters.regex(r'^broadcast_cancel'))
async def broadcast_cancel(bot, query):
    _, ident = query.data.split("#")
    if ident == 'users':
        await query.message.edit("ᴛʀʏɪɴɢ ᴛᴏ ᴄᴀɴᴄᴇʟ ᴜsᴇʀs ʙʀᴏᴀᴅᴄᴀsᴛɪɴɢ...")
        temp.USERS_CANCEL = True
    elif ident == 'groups':
        temp.GROUPS_CANCEL = True
        await query.message.edit("ᴛʀʏɪɴɢ ᴛᴏ ᴄᴀɴᴄᴇʟ ɢʀᴏᴜᴘs ʙʀᴏᴀᴅᴄᴀsᴛɪɴɢ...")


@Client.on_message(filters.command("broadcast") & filters.user(ADMINS) & filters.reply)
async def broadcast_users(bot, message):
    if lock.locked():
        return await message.reply('Currently broadcast processing, Wait for complete.')

    p = await message.reply(
        '<b>Do you want pin this message in users?</b>',
        reply_markup=ReplyKeyboardMarkup([['Yes', 'No']], one_time_keyboard=True, resize_keyboard=True)
    )
    msg = await bot.listen(chat_id=message.chat.id, user_id=message.from_user.id)
    if msg.text == 'Yes':
        is_pin = True
    elif msg.text == 'No':
        is_pin = False
    else:
        await p.delete()
        return await message.reply_text('Wrong Response!', reply_markup=ReplyKeyboardRemove())
    await p.delete()

    users = await db.get_all_users()
    b_msg = message.reply_to_message
    b_sts = await message.reply_text(text='<b>ʙʀᴏᴀᴅᴄᴀsᴛɪɴɢ ʏᴏᴜʀ ᴍᴇssᴀɢᴇs ᴛᴏ ᴜsᴇʀs ⌛️</b>', reply_markup=ReplyKeyboardRemove())
    start_time = time.time()
    total_users = await db.total_users_count()
    done = 0
    blocked = 0
    deleted = 0
    failed = 0
    success = 0
    time_taken = "0sec"

    async with lock:
        async for user in users:
            time_taken = get_readable_time(time.time() - start_time)
            if temp.USERS_CANCEL:
                temp.USERS_CANCEL = False
                await b_sts.edit(
                    f"Users broadcast Cancelled!\nCompleted in {time_taken}\n\n"
                    f"Total Users: <code>{total_users}</code>\n"
                    f"Completed: <code>{done} / {total_users}</code>\n"
                    f"Success: <code>{success}</code>\nBlocked: <code>{blocked}</code>\nDeleted: <code>{deleted}</code>"
                )
                return
            sts = await users_broadcast(int(user['id']), b_msg, is_pin)
            if sts == 'Success':
                success += 1
            elif sts == 'Blocked':
                blocked += 1
            elif sts == 'Deleted':
                deleted += 1
            else:
                failed += 1
            done += 1
            if not done % 20:
                btn = [[InlineKeyboardButton('CANCEL', callback_data='broadcast_cancel#users')]]
                try:
                    await b_sts.edit(
                        f"Users broadcast in progress...\n\nTotal Users: <code>{total_users}</code>\n"
                        f"Completed: <code>{done} / {total_users}</code>\nSuccess: <code>{success}</code>\n"
                        f"Blocked: <code>{blocked}</code>\nDeleted: <code>{deleted}</code>",
                        reply_markup=InlineKeyboardMarkup(btn)
                    )
                except Exception:
                    pass
        await b_sts.edit(
            f"Users broadcast completed.\nCompleted in {time_taken}\n\nTotal Users: <code>{total_users}</code>\n"
            f"Completed: <code>{done} / {total_users}</code>\nSuccess: <code>{success}</code>\n"
            f"Blocked: <code>{blocked}</code>\nDeleted: <code>{deleted}</code>\nFailed: <code>{failed}</code>"
        )


@Client.on_message(filters.command("grp_broadcast") & filters.user(ADMINS) & filters.reply)
async def broadcast_group(bot, message):
    if lock.locked():
        return await message.reply('Currently broadcast processing, Wait for complete.')

    p = await message.reply(
        '<b>Do you want pin this message in groups?</b>',
        reply_markup=ReplyKeyboardMarkup([['Yes', 'No']], one_time_keyboard=True, resize_keyboard=True)
    )
    msg = await bot.listen(chat_id=message.chat.id, user_id=message.from_user.id)
    if msg.text == 'Yes':
        is_pin = True
    elif msg.text == 'No':
        is_pin = False
    else:
        await p.delete()
        return await message.reply_text('Wrong Response!', reply_markup=ReplyKeyboardRemove())
    await p.delete()

    chats = await db.get_all_chats()
    b_msg = message.reply_to_message
    b_sts = await message.reply_text(text='<b>ʙʀᴏᴀᴅᴄᴀsᴛɪɴɢ ʏᴏᴜʀ ᴍᴇssᴀɢᴇs ᴛᴏ ɢʀᴏᴜᴘs ⏳</b>', reply_markup=ReplyKeyboardRemove())
    start_time = time.time()
    total_chats = await db.total_chat_count()
    done = 0
    failed = 0
    success = 0
    time_taken = "0sec"

    async with lock:
        async for chat in chats:
            time_taken = get_readable_time(time.time() - start_time)
            if temp.GROUPS_CANCEL:
                temp.GROUPS_CANCEL = False
                await b_sts.edit(
                    f"Groups broadcast Cancelled!\nCompleted in {time_taken}\n\n"
                    f"Total Groups: <code>{total_chats}</code>\nCompleted: <code>{done} / {total_chats}</code>\n"
                    f"Success: <code>{success}</code>\nFailed: <code>{failed}</code>"
                )
                return
            sts = await groups_broadcast(int(chat['id']), b_msg, is_pin)
            if sts == 'Success':
                success += 1
            else:
                failed += 1
            done += 1
            if not done % 20:
                btn = [[InlineKeyboardButton('CANCEL', callback_data='broadcast_cancel#groups')]]
                try:
                    await b_sts.edit(
                        f"Groups broadcast in progress...\n\nTotal Groups: <code>{total_chats}</code>\n"
                        f"Completed: <code>{done} / {total_chats}</code>\nSuccess: <code>{success}</code>\nFailed: <code>{failed}</code>",
                        reply_markup=InlineKeyboardMarkup(btn)
                    )
                except Exception:
                    pass
        await b_sts.edit(
            f"Groups broadcast completed.\nCompleted in {time_taken}\n\nTotal Groups: <code>{total_chats}</code>\n"
            f"Completed: <code>{done} / {total_chats}</code>\nSuccess: <code>{success}</code>\nFailed: <code>{failed}</code>"
        )
