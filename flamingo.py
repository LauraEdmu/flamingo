import discord
from discord import app_commands
import json
import logging
import aiofiles
import datetime
from collections import defaultdict
import os
import re
from datetime import timedelta, timezone
from datetime import datetime as datetime_dt
import subprocess
import asyncio
from collections import Counter
import random
import pickle
import aiosqlite
import aiohttp
import mmh3
import difflib
import pdb
from rich.traceback import install
from googletrans import Translator
import tempfile
import numexpr
from dotenv import load_dotenv

load_dotenv()

install(show_locals=True) # Enable rich traceback

# Globals

global DEV_ID
DEV_ID = '262687596642041856'

default_duration = 60
TIMEOUT_DURATION = timedelta(minutes=default_duration) # for banned word timeout

needed_intents = discord.Intents.default()
needed_intents.message_content = True
needed_intents.members = True
client = discord.Client(intents=needed_intents)
tree = app_commands.CommandTree(client)

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

log_path = os.path.join("main_logs", "bot.log")
os.makedirs(os.path.dirname(log_path), exist_ok=True)

console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
file_handler = logging.FileHandler(log_path)
file_handler.setLevel(logging.DEBUG)
formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
console_handler.setFormatter(formatter)
file_handler.setFormatter(formatter)
logger.addHandler(console_handler)
logger.addHandler(file_handler)

@client.event
async def on_ready():
    client.start_time = datetime.datetime.now() # type: ignore
    await tree.sync()

    await client.change_presence(
        status=discord.Status.online,
        activity=discord.Game("こんにちは!")
    )

    # openai_keyfile = os.path.join("keys", "openai.priv")
    # if os.path.exists(openai_keyfile):	
    #     await OAI.load_key(openai_keyfile)

    # Check if counting game file exists, if not create it
    if not os.path.exists("counting_game.txt"):
        with open("counting_game.txt", "w") as f:
            f.write("1000|0")

    logger.debug("Got to end of on_ready")

async def get_banned_words(file="banned_words.pkl") -> set:
    if os.path.exists(file):
        async with aiofiles.open(file, 'rb') as f:
            banned_words_b = await f.read()

        banned_words = pickle.loads(banned_words_b)

        async with aiofiles.open("main_logs/current_banned_words.log", 'w') as f:
            await f.write(str(banned_words))

        return banned_words
    else:
        logger.warning("Banned words list does not exist")
        return set()


async def ban_word(word: str, file="banned_words.pkl"):
    banned_words = await get_banned_words(file=file)
    banned_words.add(word)
    banned_words_b = pickle.dumps(banned_words)
    async with aiofiles.open(file, 'wb') as f:
        await f.write(banned_words_b)

async def unban_word(word: str, file="banned_words.pkl"):
    banned_words = await get_banned_words(file=file)
    banned_words.discard(word)
    banned_words_b = pickle.dumps(banned_words)
    async with aiofiles.open(file, 'wb') as f:
        await f.write(banned_words_b)


@client.event
async def on_raw_reaction_add(payload): # triggers on all messages but requires us to fetch the message
    if payload.user_id == client.user.id:
        return

    pass 

@client.event
async def on_guild_channel_create(channel):
    created_discord_timestamp = f"<t:{int(channel.created_at.timestamp())}:f>"
    await channel.send(f"First lmao (This channel was made at: {created_discord_timestamp})")
    # await channel.last_message.pin()

@client.event
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    created_discord_timestamp = f"<t:{int(channel.created_at.timestamp())}:f>"

    # fetch audit log for who created the channel
    entry = None
    async for log in channel.guild.audit_logs(limit=5, action=discord.AuditLogAction.channel_create):
        if log.target.id == channel.id:
            entry = log
            break

    if entry:
        creator = entry.user
        mention_text = f"Created by {creator.mention}"
    else:
        mention_text = "Creator unknown"

    # only send if the channel is a text channel
    if isinstance(channel, discord.TextChannel):
        await channel.send(f"First lmao — {mention_text} (This channel was made at: {created_discord_timestamp})")

async def on_raw_reaction_add(payload): # triggers on all messages but requires us to fetch the message
    if payload.user_id == client.user.id:
        return

    channel = client.get_channel(payload.channel_id)
    message = await channel.fetch_message(payload.message_id)

    await message.add_reaction(payload.emoji) # add the reaction to the message


@client.event
async def on_message(message):
    if message.author == client.user:
        return

    if isinstance(message.channel, discord.DMChannel):
        info = f"[{message.created_at}] {message.author} (ID: {message.author.id}): {message.content}"
        logger.info(f"DM: {info}")
        dms_path = os.path.join("dm", "dms")
        os.makedirs(os.path.dirname(dms_path), exist_ok=True)
        async with aiofiles.open(dms_path, 'a') as f:
            await f.write(info + "\n")

    if not isinstance(message.channel, discord.DMChannel):
        if os.path.exists("banned_words.pkl"):
            banned_words = await get_banned_words()
            banned_words_pattern = re.compile(r'\b(?:' + '|'.join(re.escape(word) for word in banned_words) + r')\b', re.IGNORECASE)
            if banned_words_pattern.search(message.content):
                logger.debug(f"{message.author.display_name} sent forbidden message: {message.content}")
                await message.delete()  # Delete the message
                # await message.channel.send(f"{message.author.mention}, you have used extreme language (such as a slur) and have been timed out.")

                # Timeout the user
                try:
                    # Timeout the user for the specified duration
                    await message.author.timeout(TIMEOUT_DURATION, reason="Used banned word(s)")
                    logger.debug(f"{message.author.display_name} timed out")
                    await message.author.send(f"Hey, you've been timed out for using exteme language (such as a slur) or another banned phrase. The timeout will expire after {default_duration} minutes")
                except discord.Forbidden as e:
                    # await message.channel.send(f"Failed to timeout {message.author.mention} due to insufficient permissions.")
                    logger.error(f"Failed to timeout {message.author.id} ({e})")
                    await message.author.send(f"I detected a banned word in your message, but I was unable to timeout you. Please avoid using banned words in the future.")
                except discord.HTTPException as e:
                    # await message.channel.send("An error occurred while attempting to timeout the user.")
                    logger.error(f"Failed to timeout {message.author.id} with HTTP Error ({e})")
                    await message.author.send(f"I detected a banned word in your message, but I was unable to timeout you. Please avoid using banned words in the future.")

@client.event
async def on_member_update(before, after):
    role = discord.utils.get(after.guild.roles, id=1410047149541949490)
    if role in after.roles and role not in before.roles:
        # Role has been added
        try:
            await after.send(f'Congratulations {after.name}, you have been given the {role.name} role!')
            logger.info(f"Sent message to {after.name} about the {role.name} role")
            # print(f'Sent message to {after.name}')
        except discord.Forbidden as e: # if discord error
            print(f'Failed to send message to {after.name}')
            logger.error(f'Failed to message {after.name} about {role.name}. E: {e}')

@client.event
async def on_member_join(member):
    try:
        await member.send(fr"Welcome to the server, {member.display_name}!")

        logger.debug(f"Send onboarding message to {member.display_name}")
    except discord.Forbidden as e:
        logger.error(f'Failed to message {member.name} on join. E: {e}')
    except Exception as e:
        logger.critical(e)

    guild = member.guild
    role = guild.get_role(1410044153630425098)
    logger.debug(f"Member {member.name} joined")
    
    if role:
        try:
            await member.add_roles(role)
            logger.info(f'Assigned {role.name} role to {member.name}')
            print(f'Assigned {role.name} role to {member.name}')
        except discord.Forbidden as e:
            logger.error(f'Failed to assign {role.name} role to {member.name}. E: {e}')
            print(f'Failed to assign {role.name} role to {member.name}')

@tree.command(name="ping", description="Check the bot's latency and status")
async def ping_command(interaction: discord.Interaction):
    latency = round(client.latency * 1000)

    latency_hash = mmh3.hash(str(latency)) # Hash the latency to get a unique number so we can track it
    last_4_hex = hex(latency_hash & 0xFFFFFFFF)[-4:] # Get the last 4 hex characters of the hash (& 0xFFFFFFFF to get rid of the sign bit)

    latency = random.gauss(latency, 5) # Add some randomness to the latency so it's not always the same from cached responses

    embed = discord.Embed(
        title="Pong! 🏓",
        description=f"Latency: {latency:,.0f}ms | #: {last_4_hex}",
        color=discord.Color.green() if latency <= 150 else discord.Color.red()
    )
    uptime = datetime.datetime.now() - client.start_time
    embed.set_footer(text=f"Bot Status: Online | Uptime: {uptime}")
    await interaction.response.send_message(embed=embed)

@tree.command(name="echo")
async def echomode(interaction, msg: str, file: discord.Attachment = None, user: discord.User = None, vc: bool = False):
    if interaction.user.id != 262687596642041856:
        await interaction.response.send_message("Permission not granted lmao", ephemeral=True)
        return

    if file:
        filename = file.filename
        file_content = await file.read()
        async with aiofiles.open(filename, "wb") as f:
            await f.write(file_content)
    
        # await interaction.response.send_message(msg, file=discord.File(f"file.{ext}"))
        await interaction.response.send_message("Done!", ephemeral=True)
        if not user:
            await interaction.channel.send(msg, file=discord.File(filename))
        else:
            await user.send(msg, file=discord.File(filename))
    else:
        # await interaction.response.send_message(msg)
        await interaction.response.send_message("Done!", ephemeral=True)
        if not user:
            await interaction.channel.send(msg)
        else:
            await user.send(msg)
    


@tree.command(name="banthisword")
async def ban_this_word(interaction, word: str):
    await ban_word(word)
    await interaction.response.send_message("done!", ephemeral=True)

@tree.command(name="unbanthisword")
async def unban_this_word(interaction, word: str):
    await unban_word(word)
    await interaction.response.send_message("done!", ephemeral=True)

### Minecraft Commands

@tree.command(name="setday")
async def mc_set_day(interaction):
    # run mcrcon
    process = await asyncio.create_subprocess_exec(
        "mcrcon",
        "-H", "kkb.laura.to",
        "-P", "2105",
        "-p", os.getenv("mcrcon_pass"),
        "time set day",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    await interaction.response.send_message("LET THERE BE LIGHT! ☀️", ephemeral=False)

ANSI_RE = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")

def strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)

async def run_mcrcon(*args: str) -> tuple[int, str, str]:
    """Run mcrcon and return (returncode, stdout_str, stderr_str) with ANSI stripped."""
    process = await asyncio.create_subprocess_exec(
        "mcrcon", *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout_b, stderr_b = await process.communicate()
    out = strip_ansi(stdout_b.decode(errors="replace")).strip()
    err = strip_ansi(stderr_b.decode(errors="replace")).strip()
    return process.returncode, out, err

@tree.command(name="pleasesircanihavesomemore", description="Gives everyone a bowl of soup")
async def mc_please_sir(interaction: discord.Interaction):

    # 1) Check who’s online
    rc, out, err = await run_mcrcon(
        "-H", "kkb.laura.to",
        "-P", "2105",
        "-p", os.getenv("mcrcon_pass"),
        "list"
    )

    # Typical `list` output: "There are 0 of a max of 20 players online: "
    online_count = 0
    m = re.search(r"There are\s+(\d+)\s+of\s+a\s+max\s+of\s+\d+\s+players\s+online", out)
    if m:
        online_count = int(m.group(1))

    if online_count == 0:
        await interaction.response.send_message(
            "No one's online right now, so I didn't hand out soup. 🍲\n"
            "Run it again when players are on :3",
            ephemeral=False
        )
        return

    # 2) Give soup to all online players
    rc2, out2, err2 = await run_mcrcon(
        "-H", "kkb.laura.to",
        "-P", "2105",
        "-p", mcrcon_pass,
        # “bowl” is just the empty item; soup is mushroom_stew (or try suspicious_stew)
        "give @a minecraft:mushroom_stew 1"
    )

    reply = "Here's a bowl of soup for everyone! 🍲"
    if out2:
        reply += f"\n```{out2}```"
    if err2:
        reply += f"\n⚠️ ```{err2}```"

    await interaction.response.send_message(reply, ephemeral=False)


### Start Bot

if __name__ == '__main__':
    logger.debug("Starting bot")

    try:    
        client.run(os.getenv("discord_api_key"))
    except Exception as e:
        logger.error(f"Error running bot: {e}", exc_info=True)
        if os.getenv("pdb_postmortem") == "True":
            pdb.post_mortem()
