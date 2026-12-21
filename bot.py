import json
import os
import re
import time
import traceback
from pathlib import Path
from collections import defaultdict, deque
from datetime import timedelta
import xml.etree.ElementTree as ET

import discord
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

# ---------------------------------------------------------------------------
# Server layout (edit freely)
#
# access levels:
#   public      -> everyone can read, nobody (except staff) can write
#   members_ro  -> verified members can read, only staff can write  (LOCKED)
#   members     -> verified members can read and write
#   superfan    -> only Super Fan role (+ staff) can see and write
#   creator     -> only Creator role (+ staff) can see and write
#   staff       -> only Moderators / Founder
# ---------------------------------------------------------------------------
ROLES = [
    # name, color, permissions, hoist, mentionable
    ("Founder", discord.Color.gold(), discord.Permissions(administrator=True), True, False),
    (
        "Moderator",
        discord.Color.blue(),
        discord.Permissions(
            kick_members=True,
            ban_members=True,
            manage_messages=True,
            moderate_members=True,
            mute_members=True,
            deafen_members=True,
        ),
        True,
        True,
    ),
    ("Creator", discord.Color.purple(), discord.Permissions.none(), True, False),
    ("Super Fan", discord.Color.magenta(), discord.Permissions.none(), True, False),
    ("Member", discord.Color.light_grey(), discord.Permissions.none(), False, False),
    # Self-assignable notification roles (picked with buttons in #get-roles)
    ("Video Alerts", discord.Color.red(), discord.Permissions.none(), False, True),
    ("Live Alerts", discord.Color.orange(), discord.Permissions.none(), False, True),
    ("Giveaway Pings", discord.Color.green(), discord.Permissions.none(), False, True),
    ("Event Pings", discord.Color.teal(), discord.Permissions.none(), False, True),
]

SELF_ROLES = [
    ("Video Alerts", "🎬"),
    ("Live Alerts", "🔴"),
    ("Giveaway Pings", "🎁"),
    ("Event Pings", "📅"),
]

STRUCTURE = [
    (
        "📢 INFO",
        [
            ("welcome", "text", "public", "Say hi and see how the server works."),
            ("rules", "text", "public", "Read the rules and verify to get access."),
            ("get-roles", "text", "members_ro", "Pick your notification roles with the buttons."),
            ("announcements", "text", "members_ro", "Important news and updates."),
        ],
    ),
    (
        "🎬 TIKTOK",
        [
            ("new-videos", "text", "members_ro", "Fresh TikTok uploads."),
            ("live-alerts", "text", "members_ro", "LIVE stream notifications."),
            ("video-ideas", "text", "members", "Suggest ideas for the next video."),
            ("polls", "text", "members", "Vote on what comes next."),
        ],
    ),
    (
        "💬 CHAT",
        [
            ("general", "text", "members", "Main chat for everyone."),
            ("media", "text", "members", "Photos, clips and memes."),
            ("promote-yourself", "text", "members", "Share your own TikTok / socials."),
            ("bot-commands", "text", "members", "Use bot commands here."),
        ],
    ),
    (
        "🤝 COMMUNITY",
        [
            ("fan-corner", "text", "members", "Fan art, edits and duets."),
            ("events", "text", "members_ro", "Community events."),
            ("giveaways", "text", "members_ro", "Giveaways and prizes."),
        ],
    ),
    (
        "⭐ VIP",
        [
            ("super-fan-lounge", "text", "superfan", "Private chat for Super Fans."),
            ("creators-lounge", "text", "creator", "Private chat for Creators."),
            ("Super Fan Voice", "voice", "superfan", None),
        ],
    ),
    (
        "🔊 VOICE",
        [
            ("General", "voice", "members", None),
            ("Live Room", "voice", "members", None),
            ("Study Room", "voice", "members", None),
            ("AFK", "voice", "members", None),
        ],
    ),
    (
        "🔒 STAFF",
        [
            ("mod-chat", "text", "staff", "Staff discussion."),
            ("logs", "text", "staff", "Moderation logs."),
        ],
    ),
]

# channel name -> access level (used by /unlock to restore the original lock)
CHANNEL_ACCESS = {
    ch_name: access for _, channels in STRUCTURE for ch_name, _, access, _ in channels
}

RULES_TEXT = (
    "**1.** Be respectful. No insults or hate speech.\n"
    "**2.** No spam or unapproved advertising.\n"
    "**3.** Do not share other people's personal information.\n"
    "**4.** No NSFW, violent or illegal content.\n"
    "**5.** Use channels for their intended purpose.\n"
    "**6.** Listen to the staff. If you disagree, DM a moderator.\n\n"
    "Press the button below to accept the rules and unlock the server."
)

WELCOME_TEXT = (
    "Welcome! 🎉 This is my official Discord server.\n\n"
    "• Read **#rules** and press **Verify** to get access.\n"
    "• Pick your notification roles in **#get-roles**.\n"
    "• New videos go to **#new-videos**.\n"
    "• LIVE alerts go to **#live-alerts**.\n"
    "• Chat with everyone in **#general**.\n\n"
    "Have fun! 🎬\n\n"
    "---\n\n"
    "Hoş geldin! 🎉 Burası resmi Discord sunucum.\n\n"
    "• **#rules** kanalını oku ve **Verify** butonuna basarak erişim al.\n"
    "• **#get-roles** kanalından bildirim rollerini seç.\n"
    "• Yeni videolar **#new-videos** kanalına düşer.\n"
    "• Canlı yayın bildirimleri **#live-alerts** kanalına düşer.\n"
    "• Herkesle **#general** kanalında sohbet et.\n\n"
    "İyi eğlenceler! 🎬"
)

ROLES_TEXT = (
    "Press a button to get or remove a notification role.\n\n"
    "🎬 **Video Alerts** - ping me for new videos\n"
    "🔴 **Live Alerts** - ping me when a LIVE starts\n"
    "🎁 **Giveaway Pings** - ping me for giveaways\n"
    "📅 **Event Pings** - ping me for community events"
)


# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------
class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Verify",
        style=discord.ButtonStyle.success,
        emoji="✅",
        custom_id="verify_member",
    )
    async def verify(self, interaction: discord.Interaction, button: discord.ui.Button):
        role = discord.utils.get(interaction.guild.roles, name="Member")
        if role is None:
            await interaction.response.send_message(
                "The Member role is missing. Ask a moderator.", ephemeral=True
            )
            return
        if role in interaction.user.roles:
            await interaction.response.send_message(
                "You are already verified. ✅", ephemeral=True
            )
            return
        try:
            await interaction.user.add_roles(role, reason="Rules accepted")
        except discord.Forbidden:
            await interaction.response.send_message(
                "I can't give you the role. Ask a moderator.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            "Welcome aboard! You now have access to the server. 🎉", ephemeral=True
        )


class RoleButton(discord.ui.Button):
    def __init__(self, role_name: str, emoji: str):
        super().__init__(
            label=role_name,
            emoji=emoji,
            style=discord.ButtonStyle.secondary,
            custom_id=f"selfrole:{role_name}",
        )
        self.role_name = role_name

    async def callback(self, interaction: discord.Interaction):
        role = discord.utils.get(interaction.guild.roles, name=self.role_name)
        if role is None:
            await interaction.response.send_message(
                "That role is missing. Ask a moderator.", ephemeral=True
            )
            return
        try:
            if role in interaction.user.roles:
                await interaction.user.remove_roles(role, reason="Self role")
                text = f"Removed **{role.name}**."
            else:
                await interaction.user.add_roles(role, reason="Self role")
                text = f"You now have **{role.name}**. ✅"
        except discord.Forbidden:
            text = "I can't change that role. Ask a moderator."
        await interaction.response.send_message(text, ephemeral=True)


class RolesView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for name, emoji in SELF_ROLES:
            self.add_item(RoleButton(name, emoji))


# ---------------------------------------------------------------------------
# Permissions
# ---------------------------------------------------------------------------
def get_roles(guild):
    """Return the roles used for permissions, or None if one is missing."""
    names = ["Moderator", "Creator", "Super Fan", "Member"]
    roles = {n: discord.utils.get(guild.roles, name=n) for n in names}
    if any(r is None for r in roles.values()):
        return None
    return roles


def build_overwrites(guild, access, roles):
    everyone = guild.default_role
    member = roles["Member"]
    mod = roles["Moderator"]
    ow = discord.PermissionOverwrite

    locked_viewer = ow(
        view_channel=True,
        read_message_history=True,
        send_messages=False,
        add_reactions=False,
    )

    if access == "public":
        ow_map = {
            everyone: ow(
                view_channel=True,
                read_message_history=True,
                send_messages=False,
                add_reactions=False,
            ),
            mod: ow(view_channel=True, send_messages=True),
        }
        # Verified roles can read but never write
        for name in ("Member", "Super Fan", "Creator"):
            ow_map[roles[name]] = locked_viewer
        return ow_map
    if access == "members_ro":
        ow_map = {
            everyone: ow(view_channel=False),
            member: ow(
                view_channel=True,
                read_message_history=True,
                send_messages=False,
                add_reactions=True,
            ),
            roles["Super Fan"]: ow(
                view_channel=True,
                read_message_history=True,
                send_messages=False,
                add_reactions=True,
            ),
            roles["Creator"]: ow(
                view_channel=True,
                read_message_history=True,
                send_messages=False,
                add_reactions=True,
            ),
            mod: ow(view_channel=True, send_messages=True, add_reactions=True),
        }
        return ow_map
    if access == "members":
        return {
            everyone: ow(view_channel=False),
            member: ow(view_channel=True, send_messages=True, connect=True, speak=True),
            mod: ow(view_channel=True, send_messages=True, connect=True, speak=True),
        }
    if access == "superfan":
        return {
            everyone: ow(view_channel=False),
            roles["Super Fan"]: ow(
                view_channel=True, send_messages=True, connect=True, speak=True
            ),
            mod: ow(view_channel=True, send_messages=True, connect=True, speak=True),
        }
    if access == "creator":
        return {
            everyone: ow(view_channel=False),
            roles["Creator"]: ow(
                view_channel=True, send_messages=True, connect=True, speak=True
            ),
            mod: ow(view_channel=True, send_messages=True, connect=True, speak=True),
        }
    # staff
    return {
        everyone: ow(view_channel=False),
        mod: ow(view_channel=True, send_messages=True, connect=True, speak=True),
    }


# ---------------------------------------------------------------------------
# Server protection (anti-raid, anti-spam)
# ---------------------------------------------------------------------------
PROTECT = {
    "join_limit": 8,        # this many joins ...
    "join_window": 30,      # ... within this many seconds = raid
    "raid_duration": 600,   # automatic raid mode lasts 10 minutes
    "spam_window": 5,       # seconds
    "spam_count": 6,        # messages in spam_window from one user = spam
    "max_mentions": 5,      # mentions in one message = mass mention
}

# Discord invites: discord.gg/x, discord.com/invite/x, dsc.gg/x, discord.me/x,
# discord.io/x, invite.gg/x and the short form .gg/x
INVITE_RE = re.compile(
    r"((?:discord\.(?:gg|me|io|li|com/invite)|discordapp\.com/invite|dsc\.gg|invite\.gg|dis\.gd)/\S*"
    r"|(?<![\w/])\.gg/\S+)",
    re.IGNORECASE,
)

# Any http(s) link, www. link or bare domain like example.com/path.
# Covers big social platforms and common shorteners through their TLDs:
# .com .net .org .io .gg .me .ly .be .tv .co .gy .gd .at .ee .do .cc .to .fm ...
LINK_RE = re.compile(
    r"(https?://\S+|www\.\S+"
    r"|\b[a-z0-9-]+\.(?:com|net|org|io|gg|me|ly|be|tv|co|info|xyz|ru|link|site|top|app|dev"
    r"|shop|store|club|online|live|fun|pro|space|website|us|uk|de|fr|tr|cc|to|fm|su|tk|ml|ga|cf"
    r"|gy|gd|at|ee|do|li|gl|page|bio|social|community|stream|video|watch|chat|zone|world|life|today"
    r")(?:/\S*)?\b)",
    re.IGNORECASE,
)

# Domains that members may post (empty = no links allowed). Example: ("tiktok.com", "youtube.com")
ALLOWED_LINK_DOMAINS = ()


# Platforms that the bot announces when a staff member posts a link.
VIDEO_PLATFORMS = ("tiktok.com", "vm.tiktok.com", "vt.tiktok.com", "youtube.com", "youtu.be", "twitch.tv")


def classify_video_link(url):
    """Return (platform_name, is_live) for a TikTok/YouTube/Twitch URL, or None."""
    low = url.lower()
    if "tiktok.com" in low or "vm.tiktok.com" in low or "vt.tiktok.com" in low:
        return ("TikTok", "/live" in low)
    if "youtube.com" in low or "youtu.be" in low:
        live = "/live/" in low or "live=1" in low or "&live" in low
        return ("YouTube", live)
    if "twitch.tv" in low:
        return ("Twitch", True)
    return None


async def share_video(message):
    """Announce TikTok/YouTube/Twitch links posted by staff in #new-videos / #live-alerts."""
    if message.author.bot or message.guild is None or not message.content:
        return
    if not is_staff(message.author):
        return
    if message.channel.name in ("new-videos", "live-alerts"):
        return
    urls = re.findall(r"https?://\S+", message.content, re.IGNORECASE)
    if not urls:
        return
    videos, lives = [], []
    for raw in urls:
        url = raw.rstrip(")]>},.")
        info = classify_video_link(url)
        if info is None:
            continue
        platform, is_live = info
        (lives if is_live else videos).append((platform, url))
    if not videos and not lives:
        return

    guild = message.guild
    if videos:
        channel = discord.utils.get(guild.text_channels, name="new-videos")
        if channel is not None:
            role = discord.utils.get(guild.roles, name="Video Alerts")
            ping = (role.mention + " ") if role else ""
            embed = discord.Embed(title="🎬 New video!", color=discord.Color.red())
            embed.description = "\n".join(f"**{p}** — {u}" for p, u in videos)
            embed.set_footer(text=f"Shared by {message.author.display_name}")
            try:
                await channel.send(content=ping, embed=embed)
            except discord.HTTPException:
                pass
    if lives:
        channel = discord.utils.get(guild.text_channels, name="live-alerts")
        if channel is not None:
            role = discord.utils.get(guild.roles, name="Live Alerts")
            ping = (role.mention + " ") if role else ""
            embed = discord.Embed(title="🔴 LIVE now!", color=discord.Color.orange())
            embed.description = "\n".join(f"**{p}** — {u}" for p, u in lives)
            embed.set_footer(text=f"Shared by {message.author.display_name}")
            try:
                await channel.send(content=ping, embed=embed)
            except discord.HTTPException:
                pass


class Protection:
    def __init__(self):
        self.joins = defaultdict(deque)
        self.raid_until = {}            # guild id -> time when auto raid mode ends
        self.raid_manual = set()        # guild ids with raid mode forced on
        self.recent = defaultdict(deque)  # (guild id, user id) -> [(text, time)]

    def raid_active(self, guild):
        if guild.id in self.raid_manual:
            return True
        return time.monotonic() < self.raid_until.get(guild.id, 0)

    def note_join(self, guild):
        """Record a join. Return True if the join rate looks like a raid."""
        now = time.monotonic()
        q = self.joins[guild.id]
        q.append(now)
        while q and now - q[0] > PROTECT["join_window"]:
            q.popleft()
        return len(q) >= PROTECT["join_limit"]

    def note_message(self, guild, user, content):
        """Record a message. Return True if the user is spamming."""
        now = time.monotonic()
        q = self.recent[(guild.id, user.id)]
        q.append((content.strip().lower(), now))
        while q and now - q[0][1] > PROTECT["spam_window"]:
            q.popleft()
        texts = [t for t, _ in q]
        if len(texts) >= PROTECT["spam_count"]:
            return True
        return len(texts) >= 4 and len(set(texts)) == 1


protection = Protection()


def is_staff(member):
    perms = member.guild_permissions
    return perms.administrator or perms.manage_messages or perms.manage_guild


async def log_event(guild, title, text, color=discord.Color.red()):
    channel = discord.utils.get(guild.text_channels, name="logs")
    if channel is None:
        return
    try:
        await channel.send(
            embed=discord.Embed(title=title, description=text, color=color)
        )
    except discord.HTTPException:
        pass


async def delete_and_timeout(message, minutes, reason):
    try:
        await message.delete()
    except discord.HTTPException:
        pass
    try:
        await message.author.timeout(timedelta(minutes=minutes), reason=reason)
    except discord.HTTPException:
        pass


async def protect_join(member):
    guild = member.guild
    if is_staff(member):
        return
    if protection.note_join(guild) and not protection.raid_active(guild):
        protection.raid_until[guild.id] = time.monotonic() + PROTECT["raid_duration"]
        await log_event(
            guild,
            "🚨 Raid detected",
            f"{PROTECT['join_limit']} joins in {PROTECT['join_window']} seconds. "
            "Raid mode is ON: new joins are kicked. "
            "Turn it off early with `/raidmode off`.",
        )
    if not protection.raid_active(guild):
        return
    try:
        await member.kick(reason="Raid protection")
        await log_event(
            guild,
            "🛡️ Raid join blocked",
            f"Kicked {member} (`{member.id}`), account created "
            f"{discord.utils.format_dt(member.created_at, 'R')}.",
        )
    except discord.HTTPException:
        await log_event(
            guild,
            "⚠️ Raid kick failed",
            f"Could not kick {member} (`{member.id}`). "
            "Check my Kick Members permission and role position.",
        )


async def protect_message(message):
    guild, author = message.guild, message.author
    if guild is None or author.bot or is_staff(author):
        return

    mentions = len(message.mentions) + len(message.role_mentions)
    if mentions >= PROTECT["max_mentions"]:
        await delete_and_timeout(message, 10, "Mass mention")
        await log_event(
            guild,
            "🛡️ Mass mention removed",
            f"{author.mention} mentioned {mentions} targets in {message.channel.mention}. "
            "Message deleted, 10 minute timeout.",
        )
        return

    if INVITE_RE.search(message.content):
        await delete_and_timeout(message, 60, "Invite link")
        await log_event(
            guild,
            "🛡️ Invite link removed",
            f"{author.mention} posted an invite link in {message.channel.mention}. "
            "Message deleted, 1 hour timeout.",
        )
        return

    content = message.content.lower()
    if LINK_RE.search(message.content) and not any(
        domain in content for domain in ALLOWED_LINK_DOMAINS
    ):
        await delete_and_timeout(message, 10, "Link")
        await log_event(
            guild,
            "🛡️ Link removed",
            f"{author.mention} posted a link in {message.channel.mention}. "
            "Message deleted, 10 minute timeout.",
        )
        return

    if protection.note_message(guild, author, message.content):
        await delete_and_timeout(message, 5, "Spam")
        await log_event(
            guild,
            "🛡️ Spam removed",
            f"{author.mention} is spamming in {message.channel.mention}. "
            "Message deleted, 5 minute timeout.",
        )


# ---------------------------------------------------------------------------
# Bot
# ---------------------------------------------------------------------------
class SetupBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True          # needed for on_member_join (anti-raid)
        intents.message_content = True  # needed to read message text (anti-spam)
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        self.add_view(VerifyView())
        self.add_view(RolesView())

    async def on_ready(self):
        for guild in self.guilds:
            await self.sync_guild(guild)
        if not check_feeds.is_running():
            check_feeds.start()
        print(f"Logged in as {self.user}. Use /setup_server in your server.")
        print("Protection is active: anti-raid on joins, anti-spam on messages.")

    async def on_guild_join(self, guild):
        await self.sync_guild(guild)

    async def on_member_join(self, member):
        await protect_join(member)

    async def on_message(self, message):
        await protect_message(message)
        await share_video(message)

    async def sync_guild(self, guild):
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)


bot = SetupBot()


async def wipe_guild(guild, keep_channel):
    """Delete every channel, category and deletable role except keep_channel."""
    for channel in list(guild.channels):
        if channel.id == keep_channel.id:
            continue
        try:
            await channel.delete(reason="Server setup: clean slate")
        except discord.HTTPException:
            pass

    # Deleting a category never deletes its channels, so this is safe.
    for category in list(guild.categories):
        try:
            await category.delete(reason="Server setup: clean slate")
        except discord.HTTPException:
            pass

    # Skip @everyone, bot/integration roles and roles at or above the bot's top role.
    bot_top = guild.me.top_role
    for role in list(guild.roles):
        if role.is_default() or role.managed or role >= bot_top:
            continue
        try:
            await role.delete(reason="Server setup: clean slate")
        except discord.HTTPException:
            pass


@bot.tree.command(
    name="setup_server",
    description="Delete all channels, categories and roles, then build the server from scratch.",
)
@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
async def setup_server(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "Only administrators can run this.", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    guild = interaction.guild

    try:
        # Keep one channel for the finish message, wipe everything else
        keep = interaction.channel
        if not isinstance(keep, discord.TextChannel):
            keep = await guild.create_text_channel("finish", reason="Server setup")
        await wipe_guild(guild, keep)

        # Roles (always fresh)
        roles = {}
        for name, color, perms, hoist, mentionable in ROLES:
            roles[name] = await guild.create_role(
                name=name,
                color=color,
                permissions=perms,
                hoist=hoist,
                mentionable=mentionable,
                reason="Server setup",
            )

        # Categories and channels (always fresh)
        created = {}
        for cat_name, channels in STRUCTURE:
            category = await guild.create_category(cat_name)

            for ch_name, kind, access, topic in channels:
                overwrites = build_overwrites(guild, access, roles)
                if kind == "text":
                    created[ch_name] = await guild.create_text_channel(
                        ch_name,
                        category=category,
                        topic=topic,
                        overwrites=overwrites,
                    )
                else:
                    await guild.create_voice_channel(
                        ch_name, category=category, overwrites=overwrites
                    )

        # Welcome, rules and roles messages
        embed = discord.Embed(
            title="👋 Welcome!",
            description=WELCOME_TEXT,
            color=discord.Color.purple(),
        )
        await created["welcome"].send(embed=embed)

        embed = discord.Embed(
            title="📜 Server Rules",
            description=RULES_TEXT,
            color=discord.Color.blue(),
        )
        await created["rules"].send(embed=embed, view=VerifyView())

        embed = discord.Embed(
            title="🎭 Pick Your Roles",
            description=ROLES_TEXT,
            color=discord.Color.green(),
        )
        await created["get-roles"].send(embed=embed, view=RolesView())

        # Turn the one leftover channel into #finish
        await keep.edit(
            name="finish",
            category=None,
            position=0,
            overwrites={
                guild.default_role: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True
                )
            },
            reason="Server setup: finish channel",
        )

        # Give the person who ran the command the Founder role
        await interaction.user.add_roles(roles["Founder"], reason="Server setup")

    except discord.Forbidden:
        await interaction.followup.send(
            "I'm missing permissions. Re-invite me with the Administrator "
            "permission and make sure my role is high enough.",
            ephemeral=True,
        )
        return
    except Exception as exc:
        traceback.print_exc()
        await interaction.followup.send(
            f"Setup stopped with an error: {type(exc).__name__}: {exc}",
            ephemeral=True,
        )
        return

    await interaction.followup.send(
        "Done! ✅ Old channels, categories and roles were deleted and the "
        "server was built again from scratch. This channel is now #finish. "
        "You received the Founder role. Keep this bot online so the "
        "buttons keep working.",
        ephemeral=True,
    )


@bot.tree.command(
    name="lockall",
    description="Re-apply the lock permissions to every template channel.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_channels=True)
async def lockall(interaction: discord.Interaction):
    perms = interaction.user.guild_permissions
    if not (perms.administrator or perms.manage_channels):
        await interaction.response.send_message(
            "You need the Manage Channels permission.", ephemeral=True
        )
        return
    roles = get_roles(interaction.guild)
    if roles is None:
        await interaction.response.send_message(
            "Roles are missing. Run /setup_server first.", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    guild = interaction.guild
    fixed = 0
    for category in guild.categories:
        for channel in category.channels:
            access = CHANNEL_ACCESS.get(channel.name)
            if access is None:
                continue
            try:
                await channel.edit(
                    overwrites=build_overwrites(guild, access, roles),
                    reason=f"Lock permissions updated by {interaction.user}",
                )
                fixed += 1
            except discord.HTTPException:
                pass
    await interaction.followup.send(
        f"🔒 Re-applied the permissions to {fixed} template channels.",
        ephemeral=True,
    )


async def _do_lock(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message(
            "You need the Manage Messages permission.", ephemeral=True
        )
        return
    channel = interaction.channel
    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message(
            "This only works in text channels.", ephemeral=True
        )
        return
    roles = get_roles(interaction.guild)
    if roles is None:
        await interaction.response.send_message(
            "Roles are missing. Run /setup_server first.", ephemeral=True
        )
        return

    try:
        # Hide the channel from members while keeping it postable by staff/bot
        await channel.set_permissions(
            interaction.guild.default_role,
            view_channel=False,
            reason=f"Locked by {interaction.user}",
        )
        for name in ("Member", "Super Fan", "Creator"):
            await channel.set_permissions(
                roles[name],
                view_channel=False,
                send_messages=False,
                add_reactions=False,
                reason=f"Locked by {interaction.user}",
            )
    except discord.Forbidden:
        await interaction.response.send_message(
            "I'm missing permissions to change this channel.", ephemeral=True
        )
        return
    # Move channel to the bottom so it stays out of the way
    try:
        await channel.edit(position=9999, reason=f"Locked by {interaction.user}")
    except discord.HTTPException:
        pass
    await interaction.response.send_message("🔒 This channel is now locked and hidden.")


@bot.tree.command(
    name="lock",
    description="Lock this channel so members can't send messages.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
async def lock(interaction: discord.Interaction):
    await _do_lock(interaction)


@bot.tree.command(
    name=".lock",
    description="Lock this channel so members can't send messages.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
async def lock_dot(interaction: discord.Interaction):
    await _do_lock(interaction)


@bot.tree.command(
    name="unlock",
    description="Unlock this channel and restore its original permissions.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
async def unlock(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message(
            "You need the Manage Messages permission.", ephemeral=True
        )
        return
    channel = interaction.channel
    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message(
            "This only works in text channels.", ephemeral=True
        )
        return
    roles = get_roles(interaction.guild)
    if roles is None:
        await interaction.response.send_message(
            "Roles are missing. Run /setup_server first.", ephemeral=True
        )
        return

    try:
        access = CHANNEL_ACCESS.get(channel.name)
        if access is not None:
            # Channel from the template: restore its original permissions
            await channel.edit(
                overwrites=build_overwrites(interaction.guild, access, roles),
                reason=f"Unlocked by {interaction.user}",
            )
        else:
            # Custom channel: restore view/send permissions
            await channel.set_permissions(
                interaction.guild.default_role,
                view_channel=None,
                reason=f"Unlocked by {interaction.user}",
            )
            for name in ("Member", "Super Fan", "Creator"):
                await channel.set_permissions(
                    roles[name],
                    view_channel=None,
                    send_messages=None,
                    add_reactions=None,
                    reason=f"Unlocked by {interaction.user}",
                )
    except discord.Forbidden:
        await interaction.response.send_message(
            "I'm missing permissions to change this channel.", ephemeral=True
        )
        return
    await interaction.response.send_message("🔓 This channel is unlocked.")


@bot.tree.command(
    name="raidmode",
    description="Turn raid mode on or off, or show its status.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(state="on, off or status")
@app_commands.choices(
    state=[
        app_commands.Choice(name="status", value="status"),
        app_commands.Choice(name="on", value="on"),
        app_commands.Choice(name="off", value="off"),
    ]
)
async def raidmode(interaction: discord.Interaction, state: app_commands.Choice[str]):
    perms = interaction.user.guild_permissions
    if not (perms.administrator or perms.manage_guild):
        await interaction.response.send_message(
            "You need the Manage Server permission.", ephemeral=True
        )
        return
    guild = interaction.guild
    if state.value == "on":
        protection.raid_manual.add(guild.id)
        text = "🛡️ Raid mode is ON. New joins are kicked."
        await log_event(guild, "🛡️ Raid mode ON", f"Turned on by {interaction.user.mention}.")
    elif state.value == "off":
        protection.raid_manual.discard(guild.id)
        protection.raid_until.pop(guild.id, None)
        text = "Raid mode is OFF."
        await log_event(
            guild, "🛡️ Raid mode OFF", f"Turned off by {interaction.user.mention}.",
            color=discord.Color.green(),
        )
    else:
        active = protection.raid_active(guild)
        text = f"Raid mode is {'ON 🛡️' if active else 'OFF'}."
    await interaction.response.send_message(text, ephemeral=True)


LINKS_FILE = Path("links.json")


def load_links():
    if not LINKS_FILE.exists():
        return []
    try:
        return json.loads(LINKS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_links(links):
    try:
        LINKS_FILE.write_text(
            json.dumps(links, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def parse_feed(xml_text):
    """Parse an Atom or RSS 2.0 feed into a list of item dicts."""
    items = []
    if not xml_text:
        return items
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return items
    ATOM = "{http://www.w3.org/2005/Atom}"
    MEDIA = "{http://search.yahoo.com/mrss/}"
    if root.tag == f"{ATOM}feed" or root.tag.endswith("}feed") or root.tag == "feed":
        for entry in root.findall(f"{ATOM}entry"):
            guid = (entry.findtext(f"{ATOM}id") or "").strip()
            title = (entry.findtext(f"{ATOM}title") or "").strip()
            link_el = entry.find(f"{ATOM}link")
            link = link_el.get("href", "") if link_el is not None else ""
            published = (
                entry.findtext(f"{ATOM}published")
                or entry.findtext(f"{ATOM}updated")
                or ""
            ).strip()
            thumb = ""
            for t in entry.iter(f"{MEDIA}thumbnail"):
                thumb = t.get("url", "")
                break
            if not thumb:
                for t in entry.iter(f"{MEDIA}content"):
                    thumb = t.get("url", "")
                    break
            items.append(
                {"guid": guid or link, "title": title, "link": link,
                 "published": published, "thumbnail": thumb}
            )
        return items
    for item in root.iter("item"):
        guid = (item.findtext("guid") or item.findtext("link") or "").strip()
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        published = (item.findtext("pubDate") or "").strip()
        thumb = ""
        enc = item.find("enclosure")
        if enc is not None:
            thumb = enc.get("url", "")
        if not thumb:
            for t in item.iter(f"{MEDIA}thumbnail"):
                thumb = t.get("url", "")
                break
        if not thumb:
            for t in item.iter(f"{MEDIA}content"):
                thumb = t.get("url", "")
                break
        items.append(
            {"guid": guid or link, "title": title, "link": link,
             "published": published, "thumbnail": thumb}
        )
    return items


async def fetch_feed(url):
    import aiohttp

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=20),
                headers={"User-Agent": "Mozilla/5.0"},
            ) as resp:
                if resp.status != 200:
                    return None
                return await resp.text()
    except Exception:
        return None


async def announce_feed_item(guild, link, item):
    target_name = link.get("target", "new-videos")
    channel = discord.utils.get(guild.text_channels, name=target_name)
    if channel is None:
        return
    platform = link.get("platform", "Video")
    role = discord.utils.get(guild.roles, name="Video Alerts")
    ping = (role.mention + " ") if role else ""
    embed = discord.Embed(
        title=f"🎬 New {platform} video!", color=discord.Color.red(), url=item["link"]
    )
    if item.get("title"):
        embed.description = item["title"]
    if item.get("thumbnail"):
        embed.set_image(url=item["thumbnail"])
    if item.get("published"):
        embed.set_footer(text=item["published"])
    try:
        await channel.send(content=ping, embed=embed)
    except discord.HTTPException:
        pass


async def resolve_youtube_rss(text):
    text = text.strip()
    if "feeds/videos.xml" in text:
        return text
    if text.startswith("UC") and " " not in text:
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={text}"
    url = text
    if "youtube.com" not in url and not url.startswith("http"):
        url = f"https://www.youtube.com/@{url.lstrip('@')}"
    import aiohttp

    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                url,
                timeout=aiohttp.ClientTimeout(total=20),
                headers={"User-Agent": "Mozilla/5.0"},
            ) as r:
                html = await r.text()
    except Exception:
        return None
    import re

    m = re.search(
        r'<link rel="alternate" type="application/rss\+xml" title="RSS" href="([^"]+)"',
        html,
    )
    if m:
        return m.group(1)
    m = re.search(r'channel_id=(UC[^"&]+)', html)
    if m:
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}"
    return None


@tasks.loop(minutes=5)
async def check_feeds():
    links = load_links()
    changed = False
    for link in links:
        guild = bot.get_guild(link.get("guild_id"))
        if guild is None:
            print(f"[feed] guild {link.get('guild_id')} not found, skipping")
            continue
        xml = await fetch_feed(link.get("rss_url", ""))
        if not xml:
            print(f"[feed] fetch failed: {link.get('rss_url')}")
            continue
        items = parse_feed(xml)
        if not items:
            print(f"[feed] no items parsed: {link.get('rss_url')}")
            continue
        print(f"[feed] {link.get('platform')} items={len(items)} last={link.get('last_guid')}")
        last = link.get("last_guid")
        guids = [i["guid"] for i in items]
        if last is None:
            link["last_guid"] = items[0]["guid"]
            changed = True
            continue
        if last not in guids:
            # previous item dropped from the feed; still announce the newest
            # item if it is new, so a video is not silently missed
            if items and items[0]["guid"] != last:
                await announce_feed_item(guild, link, items[0])
            link["last_guid"] = items[0]["guid"]
            changed = True
            continue
        new_items = []
        for it in items:
            if it["guid"] == last:
                break
            new_items.append(it)
        if not new_items:
            continue
        new_items.reverse()
        for it in new_items:
            await announce_feed_item(guild, link, it)
        link["last_guid"] = items[0]["guid"]
        changed = True
    if changed:
        save_links(links)



@bot.tree.command(
    name="link_youtube",
    description="Link a YouTube channel; new uploads are posted to #new-videos automatically.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(channel="YouTube handle (@name), channel URL or channel id (UC...)")
async def link_youtube(interaction: discord.Interaction, channel: str):
    await interaction.response.defer(ephemeral=True, thinking=True)
    rss = await resolve_youtube_rss(channel)
    if not rss:
        await interaction.followup.send(
            "Could not find the RSS feed for that channel. "
            "Try a channel id (UC...) or full channel URL.",
            ephemeral=True,
        )
        return
    links = load_links()
    new_id = max((l.get("id", 0) for l in links), default=0) + 1
    link = {
        "id": new_id,
        "guild_id": interaction.guild.id,
        "platform": "YouTube",
        "label": channel,
        "rss_url": rss,
        "target": "new-videos",
        "last_guid": None,
    }
    xml = await fetch_feed(rss)
    items = parse_feed(xml) if xml else []
    if items:
        await announce_feed_item(interaction.guild, link, items[0])
        link["last_guid"] = items[0]["guid"]
    links.append(link)
    save_links(links)
    await interaction.followup.send(
        f"✅ Linked YouTube ({channel}). Latest video posted to #new-videos. "
        "New uploads will be posted automatically.",
        ephemeral=True,
    )


@bot.tree.command(
    name="link_feed",
    description="Link any RSS feed (e.g. TikTok via rss.app) to post new items automatically.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(platform="Label, e.g. TikTok", rss_url="RSS feed URL")
async def link_feed(interaction: discord.Interaction, platform: str, rss_url: str):
    await interaction.response.defer(ephemeral=True, thinking=True)
    xml = await fetch_feed(rss_url)
    if not xml:
        await interaction.followup.send(
            "Could not fetch that RSS URL. Check it and try again.", ephemeral=True
        )
        return
    items = parse_feed(xml)
    links = load_links()
    new_id = max((l.get("id", 0) for l in links), default=0) + 1
    link = {
        "id": new_id,
        "guild_id": interaction.guild.id,
        "platform": platform,
        "label": platform,
        "rss_url": rss_url,
        "target": "new-videos",
        "last_guid": None,
    }
    if items:
        await announce_feed_item(interaction.guild, link, items[0])
        link["last_guid"] = items[0]["guid"]
    links.append(link)
    save_links(links)
    await interaction.followup.send(
        f"✅ Linked {platform} feed. Latest item posted to #new-videos. "
        "New items will be posted automatically.",
        ephemeral=True,
    )


@bot.tree.command(
    name="links",
    description="List linked accounts/feeds for this server.",
)
@app_commands.guild_only()
async def links(interaction: discord.Interaction):
    server_links = [l for l in load_links() if l.get("guild_id") == interaction.guild.id]
    if not server_links:
        await interaction.response.send_message(
            "No linked accounts. Use /link_youtube or /link_feed.", ephemeral=True
        )
        return
    lines = [
        f"`{l.get('id')}` — {l.get('platform')} ({l.get('label')}) → #{l.get('target')}"
        for l in server_links
    ]
    await interaction.response.send_message("\n".join(lines), ephemeral=True)


@bot.tree.command(
    name="unlink_feed",
    description="Remove a linked account/feed by its id.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(feed_id="Id from /links")
async def unlink_feed(interaction: discord.Interaction, feed_id: int):
    links = load_links()
    before = len(links)
    links = [
        l
        for l in links
        if not (l.get("id") == feed_id and l.get("guild_id") == interaction.guild.id)
    ]
    if len(links) == before:
        await interaction.response.send_message(
            "Feed id not found. Use /links to see ids.", ephemeral=True
        )
        return
    save_links(links)
    await interaction.response.send_message("Removed. ✅", ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN not found. Put it in a .env file.")
    bot.run(TOKEN)
