from scroll_gen import generate_profile_scroll
import sqlite3
import discord
from database import DB_NAME, is_vip_member, get_member_status_text, get_common_games, steam_code_to_id64

REPORT_CHANNEL_NAME = "report-manager"
temp_voice_channels = set()

class ReviewModal(discord.ui.Modal, title="Отзыв об игроке"):
    comment_input = discord.ui.TextInput(
        label="Комментарий о совместной игре",
        style=discord.TextStyle.paragraph,
        placeholder="Адекватный напарник, хорошая координация в матче.",
        max_length=250,
        required=True
    )

    def __init__(self, target_user_id: int):
        super().__init__()
        self.target_user_id = target_user_id

    async def on_submit(self, interaction: discord.Interaction):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute(
            "INSERT OR REPLACE INTO reviews (from_user, to_user, comment) VALUES (?, ?, ?)",
            (interaction.user.id, self.target_user_id, self.comment_input.value)
        )
        conn.commit()
        conn.close()
        await interaction.response.send_message(
            "Отзыв сохранен и отображается в статистике игрока (/stat).",
            ephemeral=True
        )

class SteamLinkModal(discord.ui.Modal, title="Привязка аккаунта Steam"):
    friend_code = discord.ui.TextInput(label="Код дружбы Steam (только цифры)", placeholder="Например: 104859283", max_length=20, required=True)
    profile_url = discord.ui.TextInput(label="Ссылка на профиль Steam (необязательно)", placeholder="https://steamcommunity.com", max_length=150, required=False)

    async def on_submit(self, interaction: discord.Interaction):
        digits = "".join(ch for ch in self.friend_code.value if ch.isdigit())
        if not digits:
            await interaction.response.send_message("Код дружбы должен содержать цифры.", ephemeral=True)
            return
        url = self.profile_url.value.strip()
        if not url:
            id64 = steam_code_to_id64(digits)
            if id64:
                url = f"https://steamcommunity.com{id64}"
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM profiles WHERE user_id = ?", (interaction.user.id,))
        if not cur.fetchone():
            conn.close()
            await interaction.response.send_message("Сначала создайте основную анкету через /profile.", ephemeral=True)
            return
        cur.execute("UPDATE profiles SET steam_code = ?, steam_url = ? WHERE user_id = ?", (digits, url, interaction.user.id))
        conn.commit()
        conn.close()
        await interaction.response.send_message(f"Аккаунт Steam успешно привязан. Код дружбы: `{digits}` | Ссылка: {url}", ephemeral=True)

class MatchActionView(discord.ui.View):
    def __init__(self, partner_id: int, guild_id: int):
        super().__init__(timeout=None)
        self.partner_id = partner_id
        self.guild_id = guild_id

    @discord.ui.button(label="Создать голосовой канал", style=discord.ButtonStyle.success)
    async def create_voice(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        bot = interaction.client

        target_guild_id = self.guild_id
        if not target_guild_id:
            conn = sqlite3.connect(DB_NAME)
            cur = conn.cursor()
            cur.execute("SELECT guild_id FROM profiles WHERE user_id = ?", (interaction.user.id,))
            row = cur.fetchone()
            conn.close()
            if row:
                target_guild_id = row[0]

        guild = bot.get_guild(target_guild_id)
        if not guild and target_guild_id:
            try:
                guild = await bot.fetch_guild(target_guild_id)
            except Exception:
                guild = None

        if not guild:
            await interaction.followup.send("Сервер не найден. Убедитесь, что бот добавлен на сервер как участник.", ephemeral=True)
            return

        m1 = guild.get_member(interaction.user.id)
        m2 = guild.get_member(self.partner_id)
        try:
            if not m1:
                m1 = await guild.fetch_member(interaction.user.id)
            if not m2:
                m2 = await guild.fetch_member(self.partner_id)
        except Exception:
            await interaction.followup.send("Один из участников не найден на сервере.", ephemeral=True)
            return

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(connect=False, view_channel=False),
            m1: discord.PermissionOverwrite(connect=True, speak=True, view_channel=True),
            m2: discord.PermissionOverwrite(connect=True, speak=True, view_channel=True),
            guild.me: discord.PermissionOverwrite(connect=True, manage_channels=True, view_channel=True)
        }

        try:
            channel = await guild.create_voice_channel(
                name=f"Комната | {m1.display_name} & {m2.display_name}",
                overwrites=overwrites,
                user_limit=2
            )
            temp_voice_channels.add(channel.id)
            button.disabled = True
            await interaction.edit_original_response(view=self)
            await interaction.followup.send(
                f"Приватный голосовой канал создан: {channel.mention}. Он удалится автоматически, когда все выйдут.",
                ephemeral=True
            )
            try:
                await m2.send(f"Напарник {m1.mention} создал для вас приватный голосовой канал на сервере {guild.name}: {channel.mention}")
            except discord.Forbidden:
                pass
        except discord.Forbidden:
            await interaction.followup.send("У бота недостаточно прав для создания голосовых каналов (требуется Manage Channels).", ephemeral=True)


    @discord.ui.button(label="Поделиться кодом Steam", style=discord.ButtonStyle.primary)
    async def share_steam(self, interaction: discord.Interaction, button: discord.ui.Button):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("SELECT steam_code, steam_url FROM profiles WHERE user_id = ?", (interaction.user.id,))
        row = cur.fetchone()
        conn.close()
        if not row or not row[0]:
            await interaction.response.send_message("У вас еще не привязан Steam. Используйте /steam на сервере.", ephemeral=True)
            return
        code_val, url = row
        id64 = steam_code_to_id64(code_val)
        lines = [f"**Напарник {interaction.user.mention} поделился кодом дружбы Steam:**", "```", code_val, "```"]
        if url:
            lines.append(f"Профиль: {url}")
        if id64:
            lines.append(f"Быстрое добавление в клиенте Steam: `steam://friends/add/{id64}`")
        try:
            partner = await interaction.client.fetch_user(self.partner_id)
            await partner.send(chr(10).join(lines))
            button.disabled = True
            await interaction.response.edit_message(view=self)
            await interaction.followup.send("Ваш код дружбы Steam отправлен напарнику в ЛС.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("Не удалось отправить сообщение (у напарника закрыты ЛС).", ephemeral=True)

    @discord.ui.button(label="Оставить комментарий", style=discord.ButtonStyle.secondary)
    async def leave_review(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ReviewModal(target_user_id=self.partner_id))

async def notify_match_dm(bot: discord.Client, user1_id: int, user2_id: int, guild_id: int, guild_name: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT name, games, rank, bio, avatar_url FROM profiles WHERE user_id = ?", (user1_id,))
    p1 = cur.fetchone()
    cur.execute("SELECT name, games, rank, bio, avatar_url FROM profiles WHERE user_id = ?", (user2_id,))
    p2 = cur.fetchone()
    conn.close()

    try:
        u1 = await bot.fetch_user(user1_id)
        u2 = await bot.fetch_user(user2_id)
    except Exception:
        return

    if p2:
        embed2 = discord.Embed(
            title=f"Взаимная симпатия на сервере {guild_name}",
            description=f"Пользователь {u2.mention} ({u2.name}) также подтвердил интерес к совместной игре.",
            color=discord.Color.brand_green()
        )
        embed2.add_field(name="Игрок", value=p2[0], inline=True)
        embed2.add_field(name="Рейтинг", value=p2[2], inline=True)
        embed2.add_field(name="Игры", value=p2[1], inline=False)
        embed2.add_field(name="О себе", value=p2[3], inline=False)
        if p2[4]:
            embed2.set_thumbnail(url=p2[4])
        try:
            await u1.send(embed=embed2, view=MatchActionView(partner_id=user2_id, guild_id=guild_id))
        except discord.Forbidden:
            pass

    if p1:
        embed1 = discord.Embed(
            title=f"Взаимная симпатия на сервере {guild_name}",
            description=f"Пользователь {u1.mention} ({u1.name}) также подтвердил интерес к совместной игре.",
            color=discord.Color.brand_green()
        )
        embed1.add_field(name="Игрок", value=p1[0], inline=True)
        embed1.add_field(name="Рейтинг", value=p1[2], inline=True)
        embed1.add_field(name="Игры", value=p1[1], inline=False)
        embed1.add_field(name="О себе", value=p1[3], inline=False)
        if p1[4]:
            embed1.set_thumbnail(url=p1[4])
        try:
            await u2.send(embed=embed1, view=MatchActionView(partner_id=user1_id, guild_id=guild_id))
        except discord.Forbidden:
            pass

class ProfileModal(discord.ui.Modal, title="Создание игровой анкеты"):
    name_age = discord.ui.TextInput(label="Ник и возраст", placeholder="Например: Александр, 19 лет", max_length=50, required=True)
    games = discord.ui.TextInput(label="Дисциплины и игры (через запятую)", placeholder="Dota 2, CS2, osu!, Terraria", max_length=120, required=True)
    rank = discord.ui.TextInput(label="Рейтинг / Опыт", placeholder="Например: 4000 MMR / Новичок / Свободная игра", max_length=50, required=True)

    def __init__(self, is_vip: bool = False):
        super().__init__()
        bio_limit = 600 if is_vip else 300
        self.bio = discord.ui.TextInput(
            label=f"О себе и требования (макс. {bio_limit} симв.)",
            style=discord.TextStyle.paragraph,
            placeholder="Поиск напарника для вечерних матчей, наличие микрофона обязательно.",
            max_length=bio_limit,
            required=True
        )
        self.add_item(self.bio)

    async def on_submit(self, interaction: discord.Interaction):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM profiles WHERE user_id = ?", (interaction.user.id,))
        is_new = cur.fetchone() is None

        avatar = interaction.user.display_avatar.url
        cur.execute(
            "INSERT OR REPLACE INTO profiles (user_id, guild_id, name, games, rank, bio, avatar_url) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (interaction.user.id, interaction.guild_id, self.name_age.value, self.games.value, self.rank.value, self.bio.value, avatar)
        )
        conn.commit()
        conn.close()

        is_user_vip = is_vip_member(interaction.user)
        if is_new:
            welcome = "Добро пожаловать в систему поиска напарников. Ваша анкета зарегистрирована. Используйте /search для поиска игроков, /party для сбора команды и /rules для ознакомления с правилами."
            if is_user_vip:
                welcome += " Активированы привилегии бустера/администратора: приоритетный показ анкеты в поиске, золотое оформление и доступ к Суперлайку."
        else:
            welcome = "Данные вашей игровой анкеты успешно обновлены."

        embed = discord.Embed(title="Анкета сохранена", description=welcome, color=discord.Color.gold() if is_user_vip else discord.Color.green())
        embed.add_field(name="Игрок", value=self.name_age.value, inline=True)
        embed.add_field(name="Рейтинг", value=self.rank.value, inline=True)
        embed.add_field(name="Игры", value=self.games.value, inline=False)
        embed.add_field(name="О себе", value=self.bio.value, inline=False)
        embed.set_thumbnail(url=avatar)
        await interaction.response.send_message(embed=embed, ephemeral=True)

class SuperLikeModal(discord.ui.Modal, title="Суперлайк: приглашение в игру"):
    invite_msg = discord.ui.TextInput(
        label="Сообщение для игрока",
        style=discord.TextStyle.paragraph,
        placeholder="Например: Идем в рейтинг через 10 минут, нужен +1 в команду.",
        max_length=200,
        required=True
    )

    def __init__(self, target_user_id: int, guild_id: int, guild_name: str, game_filter: str, online_only: bool):
        super().__init__()
        self.target_user_id = target_user_id
        self.guild_id = guild_id
        self.guild_name = guild_name
        self.game_filter = game_filter
        self.online_only = online_only

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer()
        user_id = interaction.user.id

        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("INSERT OR REPLACE INTO interactions (from_user, to_user, action) VALUES (?, ?, 'like')", (user_id, self.target_user_id))
        conn.commit()

        cur.execute("SELECT 1 FROM interactions WHERE from_user = ? AND to_user = ? AND action = 'like'", (self.target_user_id, user_id))
        is_match = cur.fetchone()
        cur.execute("SELECT name, games, rank, bio, avatar_url FROM profiles WHERE user_id = ?", (user_id,))
        my_prof = cur.fetchone()
        conn.close()

        if is_match:
            await notify_match_dm(interaction.client, user_id, self.target_user_id, self.guild_id, self.guild_name)
            await interaction.followup.send("Взаимная симпатия подтверждена. Карточка отправлена в ЛС.", ephemeral=True)
        else:
            try:
                target_user = await interaction.client.fetch_user(self.target_user_id)
                embed = discord.Embed(
                    title=f"Суперлайк с сервера {self.guild_name}",
                    description=f"Пользователь {interaction.user.mention} отправил вам прямое приглашение:\n**«{self.invite_msg.value}»**",
                    color=discord.Color.gold()
                )
                if my_prof:
                    embed.add_field(name="Игрок", value=my_prof[0], inline=True)
                    embed.add_field(name="Рейтинг", value=my_prof[2], inline=True)
                    embed.add_field(name="Игры", value=my_prof[1], inline=False)
                    embed.add_field(name="О себе", value=my_prof[3], inline=False)
                    if my_prof[4]:
                        embed.set_thumbnail(url=my_prof[4])

                await target_user.send(embed=embed, view=MatchReplyView(liker_id=user_id, guild_id=self.guild_id, guild_name=self.guild_name))
                await interaction.followup.send("Суперлайк и ваше сообщение доставлены игроку в ЛС.", ephemeral=True)
            except discord.Forbidden:
                await interaction.followup.send("Не удалось отправить сообщение в ЛС игроку (закрыты личные сообщения).", ephemeral=True)

        await show_next_profile(interaction, edit=True, game_filter=self.game_filter, online_only=self.online_only)

class ModBanView(discord.ui.View):
    def __init__(self, target_user_id: int, reason: str):
        super().__init__(timeout=None)
        self.target_user_id = target_user_id
        self.reason = reason

    @discord.ui.button(label="Забанить анкету и заблокировать доступ", style=discord.ButtonStyle.danger)
    async def ban_user_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.ban_members and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Недостаточно прав для блокировки.", ephemeral=True)
            return

        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("DELETE FROM profiles WHERE user_id = ?", (self.target_user_id,))
        cur.execute("INSERT OR REPLACE INTO banned_users (user_id, reason) VALUES (?, ?)", (self.target_user_id, self.reason))
        conn.commit()
        conn.close()

        button.disabled = True
        button.label = "Пользователь заблокирован"
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(f"Анкета пользователя <@{self.target_user_id}> удалена, доступ к боту закрыт.", ephemeral=True)

class ReportModal(discord.ui.Modal, title="Жалоба на анкету"):
    reason_input = discord.ui.TextInput(label="Причина жалобы", style=discord.TextStyle.paragraph, placeholder="Опишите нарушение правил.", max_length=250, required=True)

    def __init__(self, target_user_id: int):
        super().__init__()
        self.target_user_id = target_user_id

    async def on_submit(self, interaction: discord.Interaction):
        report_channel = discord.utils.get(interaction.guild.text_channels, name=REPORT_CHANNEL_NAME)
        if not report_channel:
            await interaction.response.send_message(f"Канал #{REPORT_CHANNEL_NAME} не найден на сервере.", ephemeral=True)
            return

        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("SELECT name, games, rank, bio FROM profiles WHERE user_id = ?", (self.target_user_id,))
        prof = cur.fetchone()
        conn.close()

        embed = discord.Embed(title="Поступила жалоба на анкету", color=discord.Color.red())
        embed.add_field(name="Нарушитель", value=f"<@{self.target_user_id}> (ID: {self.target_user_id})", inline=False)
        embed.add_field(name="Отправитель жалобы", value=f"{interaction.user.mention}", inline=False)
        embed.add_field(name="Причина", value=self.reason_input.value, inline=False)
        if prof:
            embed.add_field(name="Текст анкеты", value=f"Имя: {prof[0]}\nИгры: {prof[1]}\nРейтинг: {prof[2]}\nО себе: {prof[3]}", inline=False)

        await report_channel.send(embed=embed, view=ModBanView(target_user_id=self.target_user_id, reason=self.reason_input.value))
        await interaction.response.send_message("Жалоба направлена модераторам.", ephemeral=True)

class IncomingLikeView(discord.ui.View):
    def __init__(self, liker_id: int, guild_id: int, guild_name: str):
        super().__init__(timeout=None)
        self.liker_id = liker_id
        self.guild_id = guild_id
        self.guild_name = guild_name

    @discord.ui.button(label="Посмотреть анкету", style=discord.ButtonStyle.primary)
    async def view_profile(self, interaction: discord.Interaction, button: discord.ui.Button):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("SELECT name, games, rank, bio, avatar_url FROM profiles WHERE user_id = ?", (self.liker_id,))
        row = cur.fetchone()
        conn.close()

        if not row:
            await interaction.response.edit_message(content="Анкета данного пользователя была удалена.", view=None)
            return

        name, games, rank, bio, avatar_url = row
        embed = discord.Embed(title=f"Входящий запрос с сервера {self.guild_name}: {name}", color=discord.Color.gold())
        embed.add_field(name="Игры", value=games, inline=False)
        embed.add_field(name="Рейтинг / Опыт", value=rank, inline=True)
        embed.add_field(name="О себе", value=bio, inline=False)
        if avatar_url:
            embed.set_thumbnail(url=avatar_url)

        await interaction.response.edit_message(content=None, embed=embed, view=MatchReplyView(liker_id=self.liker_id, guild_id=self.guild_id, guild_name=self.guild_name))

    @discord.ui.button(label="Отклонить", style=discord.ButtonStyle.secondary)
    async def ignore_like(self, interaction: discord.Interaction, button: discord.ui.Button):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("INSERT OR REPLACE INTO interactions (from_user, to_user, action) VALUES (?, ?, 'skip')", (interaction.user.id, self.liker_id))
        conn.commit()
        conn.close()
        await interaction.response.edit_message(content="Запрос отклонен.", embed=None, view=None)

class MatchReplyView(discord.ui.View):
    def __init__(self, liker_id: int, guild_id: int, guild_name: str):
        super().__init__(timeout=None)
        self.liker_id = liker_id
        self.guild_id = guild_id
        self.guild_name = guild_name

    @discord.ui.button(label="Принять запрос", style=discord.ButtonStyle.success)
    async def accept_match(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("INSERT OR REPLACE INTO interactions (from_user, to_user, action) VALUES (?, ?, 'like')", (interaction.user.id, self.liker_id))
        conn.commit()
        conn.close()

        await interaction.edit_original_response(content="Взаимная симпатия подтверждена. Карточка игрока и кнопка создания комнаты направлены вам в ЛС.", embed=None, view=None)
        await notify_match_dm(interaction.client, interaction.user.id, self.liker_id, self.guild_id, self.guild_name)

    @discord.ui.button(label="Пропустить", style=discord.ButtonStyle.secondary)
    async def decline_match(self, interaction: discord.Interaction, button: discord.ui.Button):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("INSERT OR REPLACE INTO interactions (from_user, to_user, action) VALUES (?, ?, 'skip')", (interaction.user.id, self.liker_id))
        conn.commit()
        conn.close()
        await interaction.response.edit_message(content="Анкета пропущена.", embed=None, view=None)

class SwipeView(discord.ui.View):
    def __init__(self, target_user_id: int, guild_id: int, is_viewer_vip: bool, game_filter: str = None, online_only: bool = False):
        super().__init__(timeout=180)
        self.target_user_id = target_user_id
        self.guild_id = guild_id
        self.game_filter = game_filter
        self.online_only = online_only

        if is_viewer_vip:
            super_btn = discord.ui.Button(label="Суперлайк", style=discord.ButtonStyle.primary, row=0)
            super_btn.callback = self.superlike_callback
            self.add_item(super_btn)

    @discord.ui.button(label="Го играть", style=discord.ButtonStyle.success, row=0)
    async def like_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_swipe(interaction, "like")

    @discord.ui.button(label="Скип", style=discord.ButtonStyle.secondary, row=0)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_swipe(interaction, "skip")

    @discord.ui.button(label="Стоп", style=discord.ButtonStyle.danger, row=1)
    async def stop_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Поиск остановлен. Для возобновления используйте /search.", embed=None, view=None)

    @discord.ui.button(label="Пожаловаться", style=discord.ButtonStyle.secondary, row=1)
    async def report_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ReportModal(target_user_id=self.target_user_id))

    async def superlike_callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(SuperLikeModal(self.target_user_id, self.guild_id, interaction.guild.name, self.game_filter, self.online_only))

    async def process_swipe(self, interaction: discord.Interaction, action: str):
        await interaction.response.defer()
        user_id = interaction.user.id
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("INSERT OR REPLACE INTO interactions (from_user, to_user, action) VALUES (?, ?, ?)", (user_id, self.target_user_id, action))
        conn.commit()

        if action == "like":
            cur.execute("SELECT 1 FROM interactions WHERE from_user = ? AND to_user = ? AND action = 'like'", (self.target_user_id, user_id))
            is_match = cur.fetchone()
            conn.close()

            if is_match:
                await notify_match_dm(interaction.client, user_id, self.target_user_id, interaction.guild_id, interaction.guild.name)
                await interaction.followup.send("Взаимная симпатия зафиксирована. Анкета напарника и кнопка создания голосового канала отправлены вам в ЛС.", ephemeral=True)
            else:
                try:
                    target_user = await interaction.client.fetch_user(self.target_user_id)
                    await target_user.send(f"Поступил запрос на совместную игру с сервера {interaction.guild.name}.", view=IncomingLikeView(user_id, interaction.guild_id, interaction.guild.name))
                except discord.Forbidden:
                    pass
        else:
            conn.close()

        await show_next_profile(interaction, edit=True, game_filter=self.game_filter, online_only=self.online_only)

async def show_next_profile(interaction: discord.Interaction, edit: bool = False, game_filter: str = None, online_only: bool = False):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT games FROM profiles WHERE user_id = ?", (interaction.user.id,))
    my_row = cur.fetchone()
    my_games = my_row[0] if my_row else ""

    if game_filter:
        cur.execute(
            "SELECT user_id, name, games, rank, bio, avatar_url FROM profiles "
            "WHERE guild_id = ? AND user_id != ? AND LOWER(games) LIKE ? AND user_id NOT IN (SELECT to_user FROM interactions WHERE from_user = ?)",
            (interaction.guild_id, interaction.user.id, f"%{game_filter.lower()}%", interaction.user.id)
        )
    else:
        cur.execute(
            "SELECT user_id, name, games, rank, bio, avatar_url FROM profiles "
            "WHERE guild_id = ? AND user_id != ? AND user_id NOT IN (SELECT to_user FROM interactions WHERE from_user = ?)",
            (interaction.guild_id, interaction.user.id, interaction.user.id)
        )
    rows = cur.fetchall()
    conn.close()

    candidates = []
    for r in rows:
        member = interaction.guild.get_member(r[0])
        if online_only and (not member or member.status == discord.Status.offline):
            continue
        candidates.append((is_vip_member(member), member, r))

    if not candidates:
        msg = "Доступные анкеты по вашему запросу закончились. Используйте /reset для сброса истории просмотров."
        if edit:
            await interaction.edit_original_response(content=msg, embed=None, view=None)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
        return

    candidates.sort(key=lambda x: x[0], reverse=True)
    target_vip, target_member, row = candidates[0]
    target_id, name, games, rank, bio, avatar_url = row

    conn2 = sqlite3.connect(DB_NAME)
    c2 = conn2.cursor()
    c2.execute("SELECT COUNT(*) FROM interactions i1 JOIN interactions i2 ON i1.from_user = i2.to_user AND i1.to_user = i2.from_user WHERE i1.from_user = ? AND i1.action = 'like' AND i2.action = 'like'", (target_id,))
    m_cnt = c2.fetchone()[0]
    conn2.close()

    scroll_buf = await generate_profile_scroll(
        name=name, games=games, rank=rank, bio=bio,
        avatar_url=avatar_url, is_vip=target_vip,
        status_text=get_member_status_text(target_member),
        matches_count=m_cnt
    )
    file = discord.File(scroll_buf, filename="scroll.png")
    common = get_common_games(my_games, games)
    caption = f"**Общие дисциплины:** {common}" if common else None

    view = SwipeView(target_id, interaction.guild_id, is_vip_member(interaction.user), game_filter, online_only)
    if edit:
        await interaction.edit_original_response(content=caption, embed=None, attachments=[file], view=view)
    else:
        await interaction.response.send_message(content=caption, file=file, view=view, ephemeral=True)

class PartyView(discord.ui.View):
    def __init__(self, leader: discord.Member, game: str, slots: int, desc: str):
        super().__init__(timeout=3600)
        self.leader = leader
        self.game = game
        self.slots = slots
        self.desc = desc
        self.members = [leader]

    def build_embed(self) -> discord.Embed:
        embed = discord.Embed(title=f"Сбор команды: {self.game} ({len(self.members)}/{self.slots})", description=self.desc, color=discord.Color.blue())
        embed.add_field(name="Состав группы", value="\n".join([f"{i + 1}. {m.mention}" for i, m in enumerate(self.members)]), inline=False)
        return embed

    @discord.ui.button(label="Вступить в стак", style=discord.ButtonStyle.success)
    async def join_party(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user in self.members:
            await interaction.response.send_message("Вы уже в этом лобби.", ephemeral=True)
            return

        self.members.append(interaction.user)
        if len(self.members) >= self.slots:
            for item in self.children:
                item.disabled = True
            overwrites = {
                interaction.guild.default_role: discord.PermissionOverwrite(connect=False, view_channel=False),
                interaction.guild.me: discord.PermissionOverwrite(connect=True, manage_channels=True, view_channel=True)
            }
            for m in self.members:
                overwrites[m] = discord.PermissionOverwrite(connect=True, speak=True, view_channel=True)
            try:
                vc = await interaction.guild.create_voice_channel(name=f"Стак | {self.game} ({self.leader.display_name})", overwrites=overwrites, user_limit=self.slots)
                temp_voice_channels.add(vc.id)
                embed = self.build_embed()
                embed.color = discord.Color.green()
                embed.add_field(name="Статус", value=f"Группа собрана. Создан приватный голосовой канал: {vc.mention}", inline=False)
                await interaction.response.edit_message(embed=embed, view=self)
            except discord.Forbidden:
                await interaction.response.edit_message(embed=self.build_embed(), view=self)
                await interaction.followup.send("Стак собран, но у бота нет прав Manage Channels для создания войса.", ephemeral=True)
        else:
            await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Выйти", style=discord.ButtonStyle.secondary)
    async def leave_party(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user == self.leader:
            for item in self.children:
                item.disabled = True
            embed = self.build_embed()
            embed.color = discord.Color.red()
            embed.add_field(name="Статус", value="Сбор отменен лидером группы.", inline=False)
            await interaction.response.edit_message(embed=embed, view=self)
            return
        if interaction.user not in self.members:
            await interaction.response.send_message("Вы не состоите в этом лобби.", ephemeral=True)
            return
        self.members.remove(interaction.user)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

class MyProfileView(discord.ui.View):
    def __init__(self, user_id: int):
        super().__init__(timeout=60)
        self.user_id = user_id

    @discord.ui.button(label="Удалить анкету", style=discord.ButtonStyle.danger)
    async def delete_profile(self, interaction: discord.Interaction, button: discord.ui.Button):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("DELETE FROM profiles WHERE user_id = ?", (self.user_id,))
        conn.commit()
        conn.close()
        await interaction.response.edit_message(content="Ваша анкета удалена из базы данных.", embed=None, view=None)



class MatchDetailView(discord.ui.View):
    def __init__(self, partner_id: int, guild_id: int):
        super().__init__(timeout=180)
        self.partner_id = partner_id
        self.guild_id = guild_id

    @discord.ui.button(label="Создать голосовой канал", style=discord.ButtonStyle.success)
    async def create_voice(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild or interaction.client.get_guild(self.guild_id)
        if not guild:
            await interaction.followup.send("Сервер не найден.", ephemeral=True)
            return

        m1 = guild.get_member(interaction.user.id)
        m2 = guild.get_member(self.partner_id)
        if not m1 or not m2:
            await interaction.followup.send("Один из участников покинул сервер.", ephemeral=True)
            return

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(connect=False, view_channel=False),
            m1: discord.PermissionOverwrite(connect=True, speak=True, view_channel=True),
            m2: discord.PermissionOverwrite(connect=True, speak=True, view_channel=True),
            guild.me: discord.PermissionOverwrite(connect=True, manage_channels=True, view_channel=True)
        }
        try:
            channel = await guild.create_voice_channel(
                name=f"Комната | {m1.display_name} & {m2.display_name}",
                overwrites=overwrites,
                user_limit=2
            )
            temp_voice_channels.add(channel.id)
            button.disabled = True
            await interaction.edit_original_response(view=self)
            await interaction.followup.send(f"Приватный голосовой канал создан: {channel.mention}", ephemeral=True)
            try:
                await m2.send(f"Напарник {m1.mention} создал для вас приватный голосовой канал: {channel.mention}")
            except discord.Forbidden:
                pass
        except discord.Forbidden:
            await interaction.followup.send("У бота нет прав Manage Channels.", ephemeral=True)

    @discord.ui.button(label="Код Steam напарника", style=discord.ButtonStyle.primary)
    async def get_partner_steam(self, interaction: discord.Interaction, button: discord.ui.Button):
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("SELECT steam_code, steam_url FROM profiles WHERE user_id = ?", (self.partner_id,))
        row = cur.fetchone()
        conn.close()

        if not row or not row[0]:
            await interaction.response.send_message("Этот игрок еще не привязал свой Steam через /steam.", ephemeral=True)
            return

        s_code, s_url = row
        id64 = steam_code_to_id64(s_code)
        lines = [f"**Код дружбы Steam игрока <@{self.partner_id}>:**", "```", s_code, "```"]
        if s_url:
            lines.append(f"Профиль: {s_url}")
        if id64:
            lines.append(f"Быстрое добавление в клиенте: `steam://friends/add/{id64}`")
        await interaction.response.send_message(chr(10).join(lines), ephemeral=True)

    @discord.ui.button(label="Оставить комментарий", style=discord.ButtonStyle.secondary)
    async def leave_review(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ReviewModal(target_user_id=self.partner_id))


class MatchSelect(discord.ui.Select):
    def __init__(self, matches_data: list, guild_id: int):
        self.guild_id = guild_id
        options = []
        for uid, name, games, has_steam in matches_data[:25]:
            steam_mark = " [Steam]" if has_steam else ""
            desc = (games[:90] + "...") if len(games) > 90 else games
            options.append(discord.SelectOption(
                label=f"{name}{steam_mark}"[:100],
                value=str(uid),
                description=desc or "Игровая анкета"
            ))
        super().__init__(placeholder="Выберите напарника для действий...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        partner_id = int(self.values[0])
        conn = sqlite3.connect(DB_NAME)
        cur = conn.cursor()
        cur.execute("SELECT name, games, rank, bio, avatar_url, steam_code FROM profiles WHERE user_id = ?", (partner_id,))
        row = cur.fetchone()
        conn.close()

        if not row:
            await interaction.response.send_message("Анкета этого пользователя была удалена.", ephemeral=True)
            return

        name, games, rank, bio, avatar_url, steam_code = row
        member = interaction.guild.get_member(partner_id) if interaction.guild else None
        embed = discord.Embed(title=f"Напарник: {name}", description=f"Профиль Discord: <@{partner_id}>", color=discord.Color.brand_green())
        embed.add_field(name="Статус", value=get_member_status_text(member), inline=False)
        embed.add_field(name="Игры", value=games, inline=False)
        embed.add_field(name="Рейтинг / Опыт", value=rank, inline=True)
        embed.add_field(name="Steam", value="Привязан" if steam_code else "Не указан", inline=True)
        embed.add_field(name="О себе", value=bio, inline=False)
        if avatar_url:
            embed.set_thumbnail(url=avatar_url)

        await interaction.response.edit_message(embed=embed, view=MatchDetailView(partner_id=partner_id, guild_id=self.guild_id))


class MatchesListView(discord.ui.View):
    def __init__(self, matches_data: list, guild_id: int):
        super().__init__(timeout=180)
        self.add_item(MatchSelect(matches_data, guild_id))
