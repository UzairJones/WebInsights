"""What the things a website can look up mean, in plain words."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Fact:
    label: str
    text: str
    group: str              # computer: facts about it, access: needs your permission, follow: what you do, keep: what it saves
    telling: int = 0        # how well it tells this computer from others: 0 hardly, 1 a little, 2 a lot


FACTS = {
    # Almost every website asks for these
    "browser": Fact("Browser and Windows", "Which browser you use, and that it runs on Windows. Almost every website asks, to know what works for you.", "computer"),
    "language": Fact("Language", "The languages set in your browser.", "computer"),
    "screen": Fact("Screen size", "How large your screen is, and how many colours it shows.", "computer"),
    "timezone": Fact("Time zone", "Your time zone, which also gives away the part of the world you are in.", "computer"),
    "origin": Fact("Where you came from", "The page you were on before this one.", "computer"),
    "touch": Fact("Touch screen", "Whether your screen can be touched, and with how many fingers.", "computer"),
    "wish": Fact("Your privacy wish", "Whether your browser asks websites not to track you.", "computer"),
    "payment": Fact("Paying from the browser", "Whether your browser can pay for you. It doesn't see your cards.", "computer"),
    "connection": Fact("Internet speed", "Roughly how fast your connection is.", "computer"),
    # Not unusual, but each one makes your computer a little easier to recognise
    "version": Fact("Exact versions", "The exact version of your browser and of Windows.", "computer", 1),
    "processor": Fact("Processor", "How many things your processor can do at once.", "computer", 1),
    "memory": Fact("Memory", "Roughly how much memory your computer has.", "computer", 1),
    "plugins": Fact("Add-ons for documents", "What your browser can open by itself, such as PDF files.", "computer", 1),
    "disk": Fact("Disk space", "How much room there is on your disk for websites.", "computer", 1),
    # Rarely needed to show a page
    "graphics": Fact("Graphics card", "The name of your graphics card. Few pages need it, but it helps to tell computers apart.", "computer", 2),
    "drawing": Fact("Hidden drawing", "It makes your computer draw something you can't see. The result is slightly different on every kind of computer, so it works as a fingerprint.", "computer", 2),
    "sound": Fact("Silent sound", "It makes your computer calculate a sound you can't hear. The result is slightly different on every kind of computer, so it works as a fingerprint.", "computer", 2),
    "fonts": Fact("Installed fonts", "It tries dozens of fonts to see which ones you have. That shows which programs you installed.", "computer", 2),
    "voices": Fact("Reading voices", "The voices Windows can read aloud with.", "computer", 2),
    "devices": Fact("Cameras and microphones", "How many cameras, microphones and speakers you have. It can't use them without asking.", "computer", 2),
    "battery": Fact("Battery", "How full your battery is, and whether it is charging.", "computer", 2),
    "keyboard": Fact("Keyboard layout", "Which letters are on your keyboard, which shows where it was sold.", "computer", 2),
    "address": Fact("Network address", "Your address on the internet, found in a way that can also work around a VPN.", "computer", 2),
    "programs": Fact("Its own app", "Whether you have this website's app installed.", "computer", 1),
    "extensions": Fact("Browser extensions", "It tries whether certain extensions are installed in your browser.", "computer", 2),
    "local": Fact("Programs on your computer", "It tries to reach programs or devices on your computer or home network.", "computer", 2),
    # The browser asks you first
    "location": Fact("Location", "Where you are, often to within a few metres.", "access"),
    "camera": Fact("Camera", "What your camera sees.", "access"),
    "microphone": Fact("Microphone", "What your microphone hears.", "access"),
    "screenshare": Fact("Your screen", "What is on your screen.", "access"),
    "notifications": Fact("Notifications", "Sending you messages, also when the website isn't open.", "access"),
    "clipboard": Fact("Copied text", "What you copied last. That can be a password.", "access"),
    "hardware": Fact("Connected devices", "Devices connected by USB or Bluetooth.", "access"),
    "idle": Fact("Whether you are there", "Whether you are using your computer at the moment.", "access"),
    # On the page
    "typing": Fact("Typing", "Notices every key you press on the page.", "follow"),
    "fields": Fact("Forms", "Notices what you change in the boxes of a form, also before you send it.", "follow"),
    "mouse": Fact("Mouse", "Follows your mouse or finger over the page.", "follow"),
    "motion": Fact("Movement", "How your computer or phone is held and moved.", "follow"),
    # In the browser
    "cookies_read": Fact("Reads cookies", "Reads the cookies that were saved here before.", "keep"),
    "cookies_set": Fact("Saves cookies", "Saves small notes that are sent back at every visit.", "keep"),
    "storage_read": Fact("Reads its storage", "Reads what it saved in your browser before.", "keep"),
    "storage_set": Fact("Saves in its storage", "Saves information in your browser that stays until it is deleted.", "keep"),
    "database": Fact("Keeps a database", "Keeps a small database in your browser.", "keep"),
    "files": Fact("Keeps files", "Keeps its own files in your browser, so it can work without internet.", "keep"),
    "background": Fact("Works in the background", "Installs a script that can also run when no page of it is open.", "keep"),
}
