import sqlite3
import time
import discord

DB_NAME = "gamers.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS profiles ("
        "user_id INTEGER PRIMARY KEY, "
        "guild_id INTEGER, "
        "name TEXT, "
        "games TEXT, "
        "rank TEXT, "
        "bio TEXT, "
        "avatar_url TEXT, "
        "steam_code TEXT DEFAULT '', "
        "steam_url TEXT DEFAULT '')"
    )
    for col in ("steam_code TEXT DEFAULT ''", "steam_url TEXT DEFAULT ''"):
        try:
            cur.execute(f"ALTER TABLE profiles ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass

    cur.execute(
        "CREATE TABLE IF NOT EXISTS interactions ("
        "from_user INTEGER, "
        "to_user INTEGER, "
        "action TEXT, "
        "PRIMARY KEY (from_user, to_user))"
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS reviews ("
        "from_user INTEGER, "
        "to_user INTEGER, "
        "comment TEXT, "
        "PRIMARY KEY (from_user, to_user))"
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS banned_users ("
        "user_id INTEGER PRIMARY KEY, "
        "reason TEXT, "
        "expires_at INTEGER DEFAULT 0)"
    )
    try:
        cur.execute("ALTER TABLE banned_users ADD COLUMN expires_at INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass

    cur.execute(
        "CREATE TABLE IF NOT EXISTS warnings ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "user_id INTEGER, "
        "mod_id INTEGER, "
        "reason TEXT, "
        "created_at INTEGER)"
    )
    conn.commit()
    conn.close()

def steam_code_to_id64(friend_code: str) -> str:
    digits = "".join(ch for ch in friend_code if ch.isdigit())
    if not digits:
        return ""
    try:
        return str(int(digits) + 76561197960265728)
    except ValueError:
        return ""

def check_ban_status(user_id: int) -> tuple[bool, str]:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT reason, expires_at FROM banned_users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return False, ""

    reason, expires_at = row
    now = int(time.time())
    if expires_at and expires_at > 0:
        if now >= expires_at:
            cur.execute("DELETE FROM banned_users WHERE user_id = ?", (user_id,))
            conn.commit()
            conn.close()
            return False, ""
        mins_left = max(1, (expires_at - now) // 60)
        conn.close()
        return True, f"Временная блокировка (таймаут). Осталось: {mins_left} мин. Причина: {reason}"

    conn.close()
    return True, f"Перманентная блокировка. Причина: {reason}"

def is_user_banned(user_id: int) -> bool:
    banned, _ = check_ban_status(user_id)
    return banned

def is_vip_member(member: discord.Member) -> bool:
    if not member or not isinstance(member, discord.Member):
        return False
    is_booster = member.premium_since is not None
    is_admin = member.guild_permissions.administrator or member.guild_permissions.manage_guild
    return is_booster or is_admin

def get_member_status_text(member: discord.Member) -> str:
    if not member:
        return "Статус неизвестен"
    status_map = {
        discord.Status.online: "В сети",
        discord.Status.idle: "Неактивен",
        discord.Status.dnd: "Не беспокоить",
        discord.Status.offline: "Не в сети"
    }
    st = status_map.get(member.status, "Не в сети")
    game_name = None
    for act in member.activities:
        if isinstance(act, discord.Game) or act.type == discord.ActivityType.playing:
            game_name = act.name
            break
    if game_name:
        return f"{st} | Сейчас в игре: {game_name}"
    return st

def get_common_games(my_games_str: str, their_games_str: str) -> str:
    my_list = {g.strip().lower(): g.strip() for g in my_games_str.split(",") if g.strip()}
    their_list = {g.strip().lower(): g.strip() for g in their_games_str.split(",") if g.strip()}
    common = [my_list[k] for k in my_list if k in their_list]
    return ", ".join(common) if common else ""

