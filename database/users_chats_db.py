import datetime
import pytz
from motor.motor_asyncio import AsyncIOMotorClient
from info import (
    SETTINGS, PREMIUM_POINT, REF_PREMIUM, DATABASE_NAME,
    DATABASE_URI, DEFAULT_POST_MODE, SECOND_DATABASE_URI, SECOND_DATABASE_NAME
)

client = AsyncIOMotorClient(DATABASE_URI)
mydb = client[DATABASE_NAME]
fsubs = client['fsubs']

if SECOND_DATABASE_URI:
    client2 = AsyncIOMotorClient(SECOND_DATABASE_URI)
    mydb2 = client2[SECOND_DATABASE_NAME or DATABASE_NAME]
    fsubs2 = client2['fsubs']
else:
    client2 = None
    mydb2 = None
    fsubs2 = None


async def _merged_gen(cursors, key='id'):
    seen = set()
    for cur in cursors:
        if cur is None:
            continue
        async for doc in cur:
            val = doc.get(key)
            if val is not None:
                if val in seen:
                    continue
                seen.add(val)
            yield doc


class Database:
    default = SETTINGS.copy()

    def __init__(self):
        # Primary (DB1 - Legacy / Read Fallback)
        self.col = mydb.users
        self.grp = mydb.groups
        self.misc = mydb.misc
        self.verify_id = mydb.verify_id
        self.users = mydb.uersz
        self.req = mydb.requests
        self.mGrp = mydb.mGrp
        self.pmMode = mydb.pmMode
        self.stream_link = mydb.stream_link
        self.grp_and_ids = fsubs.grp_and_ids
        self.movies_update_channel = mydb.movies_update_channel
        self.update_post_mode = mydb.update_post_mode

        # Secondary (DB2 - Active Writes when SECOND_DATABASE_URI is set)
        self.col2 = mydb2.users if mydb2 is not None else None
        self.grp2 = mydb2.groups if mydb2 is not None else None
        self.misc2 = mydb2.misc if mydb2 is not None else None
        self.verify_id2 = mydb2.verify_id if mydb2 is not None else None
        self.users2 = mydb2.uersz if mydb2 is not None else None
        self.req2 = mydb2.requests if mydb2 is not None else None
        self.mGrp2 = mydb2.mGrp if mydb2 is not None else None
        self.stream_link2 = mydb2.stream_link if mydb2 is not None else None
        self.grp_and_ids2 = fsubs2.grp_and_ids if fsubs2 is not None else None
        self.movies_update_channel2 = mydb2.movies_update_channel if mydb2 is not None else None
        self.update_post_mode2 = mydb2.update_post_mode if mydb2 is not None else None

    def new_user(self, id, name):
        return dict(
            id=id,
            name=name,
            point=0,
            ban_status=dict(
                is_banned=False,
                ban_reason=""
            )
        )

    def new_group(self, id, title):
        return dict(
            id=id,
            title=title,
            chat_status=dict(
                is_disabled=False,
                reason=""
            )
        )

    async def get_settings(self, id):
        gid = int(id)
        if self.grp2 is not None:
            chat2 = await self.grp2.find_one({'id': gid})
            if chat2:
                return chat2.get('settings', self.default.copy())
        chat = await self.grp.find_one({'id': gid})
        if chat:
            return chat.get('settings', self.default.copy())
        target = self.grp2 if self.grp2 is not None else self.grp
        try:
            await target.update_one({'id': gid}, {'$set': {'settings': self.default.copy()}}, upsert=True)
        except Exception:
            pass
        return self.default.copy()

    async def update_settings(self, id, settings):
        gid = int(id)
        if self.grp2 is not None:
            chat2 = await self.grp2.find_one({'id': gid})
            if not chat2:
                chat1 = await self.grp.find_one({'id': gid})
                if chat1:
                    chat1.pop('_id', None)
                    chat1['settings'] = settings
                    await self.grp2.update_one({'id': gid}, {'$set': chat1}, upsert=True)
                    return
            await self.grp2.update_one({'id': gid}, {'$set': {'settings': settings}}, upsert=True)
            return
        await self.grp.update_one({'id': gid}, {'$set': {'settings': settings}}, upsert=True)

    async def find_join_req(self, id):
        if self.req2 is not None and await self.req2.find_one({'id': id}):
            return True
        return bool(await self.req.find_one({'id': id}))

    async def add_join_req(self, id):
        target = self.req2 if self.req2 is not None else self.req
        try:
            await target.insert_one({'id': id})
        except Exception:
            pass

    async def del_join_req(self):
        if self.req2 is not None:
            try:
                await self.req2.drop()
            except Exception:
                pass
        try:
            await self.req.drop()
        except Exception:
            pass

    async def add_user(self, id, name):
        user = self.new_user(int(id), name)
        target = self.col2 if self.col2 is not None else self.col
        try:
            await target.update_one({'id': int(id)}, {'$setOnInsert': user}, upsert=True)
        except Exception:
            pass

    async def update_point(self, id):
        uid = int(id)
        if self.col2 is not None:
            doc2 = await self.col2.find_one({'id': uid})
            if not doc2:
                doc1 = await self.col.find_one({'id': uid})
                if doc1:
                    doc1.pop('_id', None)
                    await self.col2.update_one({'id': uid}, {'$setOnInsert': doc1}, upsert=True)
            await self.col2.update_one({'id': uid}, {'$inc': {'point': 100}}, upsert=True)
            doc = await self.col2.find_one({'id': uid})
        else:
            await self.col.update_one({'id': uid}, {'$inc': {'point': 100}}, upsert=True)
            doc = await self.col.find_one({'id': uid})

        if not doc:
            return
        point = doc.get('point', 0)
        if point >= PREMIUM_POINT:
            seconds = REF_PREMIUM * 24 * 60 * 60
            oldEx = await self.get_user(uid)
            if oldEx and oldEx.get('expiry_time') and oldEx['expiry_time'] > datetime.datetime.now():
                expiry_time = oldEx['expiry_time'] + datetime.timedelta(seconds=seconds)
            else:
                expiry_time = datetime.datetime.now() + datetime.timedelta(seconds=seconds)
            await self.update_user({"id": uid, "expiry_time": expiry_time})
            target_col = self.col2 if self.col2 is not None else self.col
            await target_col.update_one({'id': uid}, {'$set': {'point': 0}})

    async def get_point(self, id):
        uid = int(id)
        if self.col2 is not None:
            doc2 = await self.col2.find_one({'id': uid})
            if doc2 is not None:
                return doc2.get('point', 0)
        doc1 = await self.col.find_one({'id': uid})
        return doc1.get('point', 0) if doc1 else None

    async def is_user_exist(self, id):
        uid = int(id)
        if self.col2 is not None and await self.col2.find_one({'id': uid}):
            return True
        return bool(await self.col.find_one({'id': uid}))

    async def total_users_count(self):
        c1 = await self.col.count_documents({})
        c2 = await self.col2.count_documents({}) if self.col2 is not None else 0
        return c1 + c2

    async def get_all_users(self):
        cursors = [self.col2.find({})] if self.col2 is not None else []
        cursors.append(self.col.find({}))
        return _merged_gen(cursors, 'id')

    async def delete_user(self, user_id):
        uid = int(user_id)
        if self.col2 is not None:
            try:
                await self.col2.delete_many({'id': uid})
            except Exception:
                pass
        try:
            await self.col.delete_many({'id': uid})
        except Exception:
            pass

    async def delete_chat(self, id):
        gid = int(id)
        if self.grp2 is not None:
            try:
                await self.grp2.delete_many({'id': gid})
            except Exception:
                pass
        try:
            await self.grp.delete_many({'id': gid})
        except Exception:
            pass

    async def get_banned(self):
        b_users = set()
        b_chats = set()
        if self.col2 is not None:
            async for u in self.col2.find({'ban_status.is_banned': True}):
                b_users.add(u['id'])
        if self.grp2 is not None:
            async for c in self.grp2.find({'chat_status.is_disabled': True}):
                b_chats.add(c['id'])
        async for u in self.col.find({'ban_status.is_banned': True}):
            b_users.add(u['id'])
        async for c in self.grp.find({'chat_status.is_disabled': True}):
            b_chats.add(c['id'])
        return list(b_users), list(b_chats)

    async def add_chat(self, chat, title):
        chat_doc = self.new_group(int(chat), title)
        target = self.grp2 if self.grp2 is not None else self.grp
        try:
            await target.update_one({'id': int(chat)}, {'$setOnInsert': chat_doc}, upsert=True)
        except Exception:
            pass

    async def get_chat(self, chat):
        gid = int(chat)
        if self.grp2 is not None:
            c2 = await self.grp2.find_one({'id': gid})
            if c2:
                return c2.get('chat_status')
        c1 = await self.grp.find_one({'id': gid})
        return False if not c1 else c1.get('chat_status')

    async def total_chat_count(self):
        c1 = await self.grp.count_documents({})
        c2 = await self.grp2.count_documents({}) if self.grp2 is not None else 0
        return c1 + c2

    async def get_all_chats(self):
        cursors = [self.grp2.find({})] if self.grp2 is not None else []
        cursors.append(self.grp.find({}))
        return _merged_gen(cursors, 'id')

    async def get_db_size(self):
        size = (await mydb.command("dbstats"))['dataSize']
        if mydb2 is not None:
            try:
                size += (await mydb2.command("dbstats"))['dataSize']
            except Exception:
                pass
        return size

    async def get_notcopy_user(self, user_id):
        uid = int(user_id)
        if self.misc2 is not None:
            u2 = await self.misc2.find_one({"user_id": uid})
            if u2:
                return u2
        u1 = await self.misc.find_one({"user_id": uid})
        if u1:
            return u1
        ist_timezone = pytz.timezone('Asia/Kolkata')
        res = {
            "user_id": uid,
            "last_verified": datetime.datetime(2020, 5, 17, 0, 0, 0, tzinfo=ist_timezone),
            "second_time_verified": datetime.datetime(2019, 5, 17, 0, 0, 0, tzinfo=ist_timezone),
        }
        target = self.misc2 if self.misc2 is not None else self.misc
        try:
            await target.insert_one(res)
        except Exception:
            pass
        return res

    async def update_notcopy_user(self, user_id, value: dict):
        uid = int(user_id)
        if self.misc2 is not None:
            u2 = await self.misc2.find_one({"user_id": uid})
            if not u2:
                u1 = await self.misc.find_one({"user_id": uid})
                if u1:
                    u1.pop('_id', None)
                    u1.update(value)
                    return await self.misc2.update_one({"user_id": uid}, {"$set": u1}, upsert=True)
            return await self.misc2.update_one({"user_id": uid}, {"$set": value}, upsert=True)
        return await self.misc.update_one({"user_id": uid}, {"$set": value}, upsert=True)

    async def is_user_verified(self, user_id):
        user = await self.get_notcopy_user(user_id)
        ist_timezone = pytz.timezone('Asia/Kolkata')
        pastDate = user.get("last_verified", datetime.datetime(2020, 5, 17, 0, 0, 0, tzinfo=ist_timezone))
        pastDate = pastDate.astimezone(ist_timezone)
        current_time = datetime.datetime.now(tz=ist_timezone)
        seconds_since_midnight = (current_time - datetime.datetime(current_time.year, current_time.month, current_time.day, 0, 0, 0, tzinfo=ist_timezone)).total_seconds()
        return (current_time - pastDate).total_seconds() <= seconds_since_midnight

    async def user_verified(self, user_id):
        user = await self.get_notcopy_user(user_id)
        ist_timezone = pytz.timezone('Asia/Kolkata')
        pastDate = user.get("second_time_verified", datetime.datetime(2019, 5, 17, 0, 0, 0, tzinfo=ist_timezone))
        pastDate = pastDate.astimezone(ist_timezone)
        current_time = datetime.datetime.now(tz=ist_timezone)
        seconds_since_midnight = (current_time - datetime.datetime(current_time.year, current_time.month, current_time.day, 0, 0, 0, tzinfo=ist_timezone)).total_seconds()
        return (current_time - pastDate).total_seconds() <= seconds_since_midnight

    async def use_second_shortener(self, user_id, time_gap):
        user = await self.get_notcopy_user(user_id)
        ist_timezone = pytz.timezone('Asia/Kolkata')
        if not user.get("second_time_verified"):
            await self.update_notcopy_user(user_id, {"second_time_verified": datetime.datetime(2019, 5, 17, 0, 0, 0, tzinfo=ist_timezone)})
            user = await self.get_notcopy_user(user_id)
        if await self.is_user_verified(user_id):
            pastDate = user["last_verified"].astimezone(ist_timezone)
            current_time = datetime.datetime.now(tz=ist_timezone)
            if (current_time - pastDate) > datetime.timedelta(seconds=time_gap):
                second_time = user["second_time_verified"].astimezone(ist_timezone)
                return second_time < pastDate
        return False

    async def use_third_shortener(self, user_id, time_gap):
        user = await self.get_notcopy_user(user_id)
        ist_timezone = pytz.timezone('Asia/Kolkata')
        if not user.get("third_time_verified"):
            await self.update_notcopy_user(user_id, {"third_time_verified": datetime.datetime(2018, 5, 17, 0, 0, 0, tzinfo=ist_timezone)})
            user = await self.get_notcopy_user(user_id)
        if await self.user_verified(user_id):
            pastDate = user["second_time_verified"].astimezone(ist_timezone)
            current_time = datetime.datetime.now(tz=ist_timezone)
            if (current_time - pastDate) > datetime.timedelta(seconds=time_gap):
                third_time = user["third_time_verified"].astimezone(ist_timezone)
                return third_time < pastDate
        return False

    async def create_verify_id(self, user_id: int, hash_str):
        res = {"user_id": user_id, "hash": hash_str, "verified": False}
        target = self.verify_id2 if self.verify_id2 is not None else self.verify_id
        return await target.insert_one(res)

    async def get_verify_id_info(self, user_id: int, hash_str):
        if self.verify_id2 is not None:
            info = await self.verify_id2.find_one({"user_id": user_id, "hash": hash_str})
            if info:
                return info
        return await self.verify_id.find_one({"user_id": user_id, "hash": hash_str})

    async def update_verify_id_info(self, user_id, hash_str, value: dict):
        if self.verify_id2 is not None:
            res = await self.verify_id2.update_one({"user_id": user_id, "hash": hash_str}, {"$set": value})
            if res.matched_count:
                return res
        return await self.verify_id.update_one({"user_id": user_id, "hash": hash_str}, {"$set": value})

    async def get_user(self, user_id):
        if self.users2 is not None:
            u2 = await self.users2.find_one({"id": user_id})
            if u2:
                return u2
        return await self.users.find_one({"id": user_id})

    async def update_user(self, user_data):
        target = self.users2 if self.users2 is not None else self.users
        await target.update_one({"id": user_data["id"]}, {"$set": user_data}, upsert=True)

    async def has_premium_access(self, user_id):
        user_data = await self.get_user(user_id)
        if user_data:
            expiry_time = user_data.get("expiry_time")
            if expiry_time is None:
                return False
            if isinstance(expiry_time, datetime.datetime) and datetime.datetime.now() <= expiry_time:
                return True
            await self.remove_premium_access(user_id)
        return False

    async def update_one(self, filter_query, update_data):
        ok = False
        if self.users2 is not None:
            try:
                r2 = await self.users2.update_one(filter_query, update_data)
                if r2.matched_count == 1:
                    ok = True
            except Exception:
                pass
        try:
            r1 = await self.users.update_one(filter_query, update_data)
            if r1.matched_count == 1:
                ok = True
        except Exception:
            pass
        return ok

    async def get_expired(self, current_time):
        expired_users = []
        seen = set()
        if self.users2 is not None:
            async for user in self.users2.find({"expiry_time": {"$lt": current_time}}):
                seen.add(user["id"])
                expired_users.append(user)
        async for user in self.users.find({"expiry_time": {"$lt": current_time}}):
            if user["id"] not in seen:
                if self.users2 is not None:
                    u2 = await self.users2.find_one({"id": user["id"]})
                    if u2 and u2.get("expiry_time") and u2["expiry_time"] >= current_time:
                        continue
                expired_users.append(user)
        return expired_users

    async def remove_premium_access(self, user_id):
        if self.users2 is not None:
            try:
                await self.users2.update_one({"id": user_id}, {"$set": {"expiry_time": None}}, upsert=True)
            except Exception:
                pass
        try:
            res = await self.users.update_one({"id": user_id}, {"$set": {"expiry_time": None}})
            return res.matched_count == 1 or self.users2 is not None
        except Exception:
            return self.users2 is not None

    async def get_set_grp_links(self, links=None, ispm=None, index=0):
        try:
            if links is not None and ispm is not None:
                target = self.mGrp2 if self.mGrp2 is not None else self.mGrp
                await target.update_one({}, {'$set': {'links': links, "ispm": bool(ispm)}}, upsert=True)
            else:
                myLinks = None
                if self.mGrp2 is not None:
                    myLinks = await self.mGrp2.find_one({})
                if myLinks is None:
                    myLinks = await self.mGrp.find_one({})
                if myLinks is not None:
                    if index == 0:
                        return myLinks.get("links")[0], myLinks.get("ispm")
                    return myLinks.get("links")[1]
                return ("https://t.me/bisal_files", False) if index == 0 else "https://t.me/bisal_files"
        except Exception as e:
            print(f"got err in db set : {e}")
            return ("https://t.me/bisal_files", False) if index == 0 else "https://t.me/bisal_files"

    async def set_stream_link(self, link):
        target = self.stream_link2 if self.stream_link2 is not None else self.stream_link
        await target.update_one({}, {'$set': {'link': link}}, upsert=True)

    async def get_stream_link(self):
        if self.stream_link2 is not None:
            l2 = await self.stream_link2.find_one({})
            if l2 is not None:
                return l2.get("link")
        link = await self.stream_link.find_one({})
        return link.get("link") if link is not None else None

    async def del_stream_link(self):
        ok = False
        if self.stream_link2 is not None:
            try:
                if (await self.stream_link2.delete_one({})).deleted_count > 0:
                    ok = True
            except Exception:
                pass
        try:
            if (await self.stream_link.delete_one({})).deleted_count > 0:
                ok = True
        except Exception:
            pass
        return ok

    async def setFsub(self, grpID, fsubID):
        target = self.grp_and_ids2 if self.grp_and_ids2 is not None else self.grp_and_ids
        return await target.update_one({'grpID': grpID}, {'$set': {'grpID': grpID, "fsubID": fsubID}}, upsert=True)

    async def getFsub(self, grpID):
        if self.grp_and_ids2 is not None:
            l2 = await self.grp_and_ids2.find_one({"grpID": grpID})
            if l2 is not None:
                return l2.get("fsubID")
        link = await self.grp_and_ids.find_one({"grpID": grpID})
        return link.get("fsubID") if link is not None else None

    async def delFsub(self, grpID):
        ok = False
        if self.grp_and_ids2 is not None:
            try:
                if (await self.grp_and_ids2.delete_one({"grpID": grpID})).deleted_count != 0:
                    ok = True
            except Exception:
                pass
        try:
            if (await self.grp_and_ids.delete_one({"grpID": grpID})).deleted_count != 0:
                ok = True
        except Exception:
            pass
        return ok

    async def movies_update_channel_id(self, id=None):
        if id is None:
            if self.movies_update_channel2 is not None:
                m2 = await self.movies_update_channel2.find_one({})
                if m2 is not None:
                    return m2.get("id")
            myLinks = await self.movies_update_channel.find_one({})
            return myLinks.get("id") if myLinks is not None else None
        target = self.movies_update_channel2 if self.movies_update_channel2 is not None else self.movies_update_channel
        return await target.update_one({}, {'$set': {'id': id}}, upsert=True)

    async def del_movies_channel_id(self):
        ok = False
        if self.movies_update_channel2 is not None:
            try:
                if (await self.movies_update_channel2.delete_one({})).deleted_count > 0:
                    ok = True
            except Exception:
                pass
        try:
            if (await self.movies_update_channel.delete_one({})).deleted_count > 0:
                ok = True
        except Exception:
            pass
        return ok

    async def update_post_mode_handle(self, index=0):
        post_mode = None
        if self.update_post_mode2 is not None:
            post_mode = await self.update_post_mode2.find_one({})
        if post_mode is None:
            post_mode = await self.update_post_mode.find_one({})
        if post_mode is None:
            post_mode = DEFAULT_POST_MODE.copy()
        else:
            post_mode.pop('_id', None)
        if index == 1:
            post_mode["singel_post_mode"] = not post_mode.get("singel_post_mode", True)
        elif index == 2:
            post_mode["all_files_post_mode"] = not post_mode.get("all_files_post_mode", True)
        target = self.update_post_mode2 if self.update_post_mode2 is not None else self.update_post_mode
        try:
            await target.update_one({}, {"$set": post_mode}, upsert=True)
        except Exception:
            pass
        return post_mode


db = Database()
