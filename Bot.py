import sqlite3
import discord
from discord import app_commands
from discord.ext import commands
from database import DB_NAME, init_db, is_user_banned, is_vip_member
from views import (
    temp_voice_channels, ProfileModal, MyProfileView,
    PartyView, SteamLinkModal, MatchesListView, show_next_profile
)


from config import TOKEN

class GamerBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.presences = True
        intents.voice_states = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        init_db()
        await self.tree.sync()

bot = GamerBot()

@bot.event
async def on_ready():
    for guild in bot.guilds:
        bot.tree.copy_global_to(guild=guild)
        await bot.tree.sync(guild=guild)
    print(f"Бот {bot.user} успешно запущен и команды синхронизированы.")

@bot.event
async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    if before.channel and before.channel.id in temp_voice_channels:
        if len(before.channel.members) == 0:
            temp_voice_channels.discard(before.channel.id)
            try:
                await before.channel.delete(reason="Временный голосовой канал опустел")
            except Exception:
                pass

@bot.tree.command(name="profile", description="Создать или редактировать игровую анкету")
async def profile_cmd(interaction: discord.Interaction):
    if is_user_banned(interaction.user.id):
        await interaction.response.send_message("Ваш доступ к системе заблокирован администрацией.", ephemeral=True)
        return
    await interaction.response.send_modal(ProfileModal(is_vip=is_vip_member(interaction.user)))

@bot.tree.command(name="myprofile", description="Посмотреть или удалить свою текущую анкету")
async def myprofile_cmd(interaction: discord.Interaction):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT name, games, rank, bio, avatar_url FROM profiles WHERE user_id = ?", (interaction.user.id,))
    row = cur.fetchone()
    conn.close()

    if not row:
        await interaction.response.send_message("У вас еще нет анкеты. Используйте /profile.", ephemeral=True)
        return

    name, games, rank, bio, avatar_url = row
    vip = is_vip_member(interaction.user)
    embed = discord.Embed(title=f"Ваша анкета: {name}", color=discord.Color.gold() if vip else discord.Color.blurple())
    if vip:
        embed.add_field(name="Привилегии", value="Приоритетный показ анкеты и доступ к Суперлайку", inline=False)
    embed.add_field(name="Игры", value=games, inline=False)
    embed.add_field(name="Рейтинг / Опыт", value=rank, inline=True)
    embed.add_field(name="О себе", value=bio, inline=False)
    if avatar_url:
        embed.set_thumbnail(url=avatar_url)

    await interaction.response.send_message(embed=embed, view=MyProfileView(user_id=interaction.user.id), ephemeral=True)

@bot.tree.command(name="search", description="Начать поиск напарников")
@app_commands.describe(game="Название игры для фильтрации", online_only="Только игроки в сети")
async def search_cmd(interaction: discord.Interaction, game: str = None, online_only: bool = False):
    if is_user_banned(interaction.user.id):
        await interaction.response.send_message("Ваш доступ к системе заблокирован администрацией.", ephemeral=True)
        return

    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM profiles WHERE user_id = ?", (interaction.user.id,))
    has_profile = cur.fetchone()
    conn.close()

    if not has_profile:
        await interaction.response.send_message("Сначала заполните анкету через /profile.", ephemeral=True)
        return

    await show_next_profile(interaction, edit=False, game_filter=game, online_only=online_only)

@bot.tree.command(name="party", description="Создать открытый набор команды на 2-5 человек")
@app_commands.describe(game="Игра", slots="Количество игроков (2-5)", description="Требования к тиммейтам")
async def party_cmd(interaction: discord.Interaction, game: str, slots: app_commands.Range[int, 2, 5], description: str):
    if is_user_banned(interaction.user.id):
        await interaction.response.send_message("Ваш доступ к системе заблокирован администрацией.", ephemeral=True)
        return

    view = PartyView(leader=interaction.user, game=game, slots=slots, desc=description)
    await interaction.response.send_message(embed=view.build_embed(), view=view)

@bot.tree.command(name="reset", description="Сбросить историю просмотров анкет")
async def reset_cmd(interaction: discord.Interaction):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM interactions WHERE from_user = ?", (interaction.user.id,))
    conn.commit()
    conn.close()
    await interaction.response.send_message("История просмотров очищена.", ephemeral=True)

@bot.tree.command(name="stat", description="Посмотреть статистику мэтчей и комментарии об игроке")
@app_commands.describe(member="Пользователь (необязательно)")
async def stat_cmd(interaction: discord.Interaction, member: discord.Member = None):
    target = member or interaction.user
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    cur.execute(
        "SELECT COUNT(*) FROM interactions i1 "
        "JOIN interactions i2 ON i1.from_user = i2.to_user AND i1.to_user = i2.from_user "
        "WHERE i1.from_user = ? AND i1.action = 'like' AND i2.action = 'like'",
        (target.id,)
    )
    matches_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM interactions WHERE to_user = ? AND action = 'like'", (target.id,))
    likes_count = cur.fetchone()[0]

    cur.execute("SELECT from_user, comment FROM reviews WHERE to_user = ? LIMIT 5", (target.id,))
    reviews = cur.fetchall()
    conn.close()

    embed = discord.Embed(
        title=f"Статистика игрока {target.display_name}",
        color=discord.Color.gold() if is_vip_member(target) else discord.Color.dark_grey()
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="Взаимные мэтчи", value=str(matches_count), inline=True)
    embed.add_field(name="Получено симпатий", value=str(likes_count), inline=True)

    comments_text = "\n".join([f"— <@{a}>: «{t}»" for a, t in reviews]) if reviews else "Комментарии отсутствуют."
    embed.add_field(name="Комментарии тиммейтов", value=comments_text, inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="top", description="Топ игроков сервера по количеству мэтчей")
async def top_cmd(interaction: discord.Interaction):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT DISTINCT p.user_id, p.name, p.games, p.steam_code FROM profiles p "
        "JOIN interactions i1 ON p.user_id = i1.to_user "
        "JOIN interactions i2 ON p.user_id = i2.from_user "
        "WHERE i1.from_user = ? AND i1.action = ? "
        "AND i2.to_user = ? AND i2.action = ?",
        (interaction.user.id, "like", interaction.user.id, "like")
    )
    rows = cur.fetchall()
    conn.close()

    if not rows:
        await interaction.response.send_message(f"У пользователя {target.mention} нет активных предупреждений.", ephemeral=True)
        return

    lines = [f"**#{wid}** — {reason} (выдал: <@{mod_id}>)" for wid, mod_id, reason in rows]
    embed = discord.Embed(
        title=f"Предупреждения игрока {target.display_name} ({len(rows)}/3)",
        description="\n".join(lines),
        color=discord.Color.orange()
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="clear_warns", description="[Админ] Снять все предупреждения с пользователя")
@app_commands.default_permissions(ban_members=True)
@app_commands.describe(member="Пользователь")
async def clear_warns_cmd(interaction: discord.Interaction, member: discord.Member):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM warnings WHERE user_id = ?", (member.id,))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"Все предупреждения пользователя {member.mention} аннулированы.", ephemeral=True)



@bot.tree.command(name="steam", description="Привязать код дружбы и профиль Steam к анкете")
async def steam_cmd(interaction: discord.Interaction):
    if is_user_banned(interaction.user.id):
        await interaction.response.send_message("Ваш доступ к системе заблокирован администрацией.", ephemeral=True)
        return
    await interaction.response.send_modal(SteamLinkModal())


@bot.tree.command(name="matches", description="Список всех ваших взаимных мэтчей и быстрые действия")
async def matches_cmd(interaction: discord.Interaction):
    if is_user_banned(interaction.user.id):
        await interaction.response.send_message("Ваш доступ к системе заблокирован администрацией.", ephemeral=True)
        return
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT p.user_id, p.name, p.games, p.steam_code FROM profiles p "
        "JOIN interactions i1 ON p.user_id = i1.to_user "
        "JOIN interactions i2 ON p.user_id = i2.from_user "
        "WHERE i1.from_user = ? AND i1.action = 'like' "
        "AND i2.to_user = ? AND i2.action = 'like' "
        "AND p.guild_id = ?",
        (interaction.user.id, interaction.user.id, interaction.guild_id)
    )
    rows = cur.fetchall()
    conn.close()
    if not rows:
        await interaction.response.send_message("У вас пока нет взаимных мэтчей на этом сервере. Используйте /search.", ephemeral=True)
        return
    lines = [f"**{idx}.** <@{uid}> ({name}) — {games}" for idx, (uid, name, games, _) in enumerate(rows, 1)]
    embed = discord.Embed(title=f"Ваши взаимные мэтчи ({len(rows)})", description=chr(10).join(lines[:25]), color=discord.Color.brand_green())
    await interaction.response.send_message(embed=embed, view=MatchesListView(rows, interaction.guild_id), ephemeral=True)

from config import TOKEN
bot.run(TOKEN)

