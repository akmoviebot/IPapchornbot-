import time
import datetime
import pytz
from typing import Union, Optional, AsyncGenerator
from aiohttp import web
from pyrogram import Client, types
from database.ia_filterdb import ensure_all_indexes
from database.users_chats_db import db
from info import API_ID, API_HASH, ADMINS, BOT_TOKEN, LOG_CHANNEL, PORT
from utils import temp
from plugins import web_server, check_expired_premium


class Bot(Client):
    def __init__(self):
        super().__init__(
            name='direct-bot_2',
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            sleep_threshold=5,
            workers=150,
            plugins={"root": "plugins"}
        )

    async def start(self):
        st = time.time()
        temp.START_TIME = st
        b_users, b_chats = await db.get_banned()
        temp.BANNED_USERS = b_users
        temp.BANNED_CHATS = b_chats
        await super().start()
        await ensure_all_indexes()
        me = await self.get_me()
        temp.ME = me.id
        temp.U_NAME = me.username
        temp.B_NAME = me.first_name
        temp.B_LINK = me.mention
        self.username = '@' + me.username
        self.loop.create_task(check_expired_premium(self))
        print(f"{me.first_name} is started now ❤️")

        tz = pytz.timezone('Asia/Kolkata')
        today = datetime.date.today()
        now = datetime.datetime.now(tz)
        timee = now.strftime("%I:%M:%S %p")

        app_runner = web.AppRunner(await web_server())
        await app_runner.setup()
        await web.TCPSite(app_runner, "0.0.0.0", int(PORT)).start()

        try:
            await self.send_message(
                chat_id=LOG_CHANNEL,
                text=f"<b>{me.mention} ʀᴇsᴛᴀʀᴛᴇᴅ 🤖\n\n📆 ᴅᴀᴛᴇ - <code>{today}</code>\n🕙 ᴛɪᴍᴇ - <code>{timee}</code>\n🌍 ᴛɪᴍᴇ ᴢᴏɴᴇ - <code>Asia/Kolkata</code></b>"
            )
        except Exception as e:
            print(f"Log channel notify error: {e}")

        seconds = int(time.time() - st)
        for admin in ADMINS:
            try:
                await self.send_message(
                    chat_id=admin,
                    text=f"<b>✅ ʙᴏᴛ ʀᴇsᴛᴀʀᴛᴇᴅ\n🕥 ᴛɪᴍᴇ ᴛᴀᴋᴇɴ - <code>{seconds} sᴇᴄᴏɴᴅs</code></b>"
                )
            except Exception:
                pass

    async def stop(self, *args):
        await super().stop()
        print("Bot stopped.")

    async def iter_messages(
        self,
        chat_id: Union[int, str],
        limit: int,
        offset: int = 0,
    ) -> Optional[AsyncGenerator["types.Message", None]]:
        current = offset
        while True:
            new_diff = min(200, limit - current)
            if new_diff <= 0:
                return
            messages = await self.get_messages(chat_id, list(range(current, current + new_diff + 1)))
            for message in messages:
                yield message
                current += 1


app = Bot()
app.run()
