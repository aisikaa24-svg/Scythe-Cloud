import os
import re
import asyncio
import random
from telethon import TelegramClient, events
from dotenv import load_dotenv
from state_manager import StateManager
from datetime import datetime

# Load configuration from config.env
load_dotenv('config.env')

API_ID = os.getenv('API_ID')
API_HASH = os.getenv('API_HASH')
PHONE_NUMBER = os.getenv('PHONE_NUMBER')

# Regex for card patterns (supports |, /, space, :, -)
CARD_REGEX = r'(\d{14,16})(?:[\s/|:-]+)(\d{1,2})(?:[\s/|:-]+)(\d{2,4})(?:(?:[\s/|:-]+)(\d{3,4}))?'

# --- STEALTH CONFIGURATION ---
MESSAGE_PROCESS_LIMIT = 500 # High throughput for backlog catch-up
MIN_DELAY = 1.0 # Faster local processing jitter
MAX_DELAY = 5.0
CHAT_TRANSITION_DELAY = (10, 30) # Seconds (shortened for testing, but still safe)
SLEEP_WINDOW = (1, 7) # 1 AM to 7 AM - Ghost Mode Sleep

state = StateManager()

def is_luhn_valid(number):
    """Standard Luhn MOD-10 algorithm."""
    digits = [int(d) for d in str(number)]
    checksum = 0
    reverse_digits = digits[::-1]
    for i, d in enumerate(reverse_digits):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0

def is_card_expired(month, year):
    """
    Check if a card is expired based on expiration month and year.
    
    Args:
        month: String representing month (1-2 digits, e.g., "3" or "03")
        year: String representing year (2-4 digits, e.g., "24" or "2024")
    
    Returns:
        True if card is expired, False otherwise
    """
    current_date = datetime.utcnow()
    current_year = current_date.year
    current_month = current_date.month
    
    # Convert month and year to integers
    card_month = int(month)
    card_year = int(year)
    
    # Normalize 2-digit years to 4-digit format (prefix "20")
    if card_year < 100:
        card_year = 2000 + card_year
    
    # Card is expired if:
    # - year is less than current year, OR
    # - year equals current year AND month is less than current month
    if card_year < current_year:
        return True
    if card_year == current_year and card_month < current_month:
        return True
    
    return False

def obfuscate_card_number(original):
    """
    Takes original card (15-digit Amex or 16-digit Visa/MC), keeps prefix,
    generates a random valid Luhn-compliant ending preserving card length.
    """
    if len(original) < 13: return original
    prefix = original[:-4]
    mid = "".join([str(random.randint(0, 9)) for _ in range(3)])
    candidate = prefix + mid
    digits = [int(d) for d in candidate]
    checksum = 0
    reverse_digits = digits[::-1]
    for i, d in enumerate(reverse_digits):
        if i % 2 == 0:
            d *= 2
            if d > 9: d -= 9
        checksum += d
    check_digit = (10 - (checksum % 10)) % 10
    return candidate + str(check_digit)

def is_night_mode():
    current_hour = datetime.now().hour
    return SLEEP_WINDOW[0] <= current_hour < SLEEP_WINDOW[1]

async def human_delay(min_s=MIN_DELAY, max_s=MAX_DELAY):
    delay = random.uniform(min_s, max_s)
    await asyncio.sleep(delay)

async def collect_ghost_mode():
    print("--- [ Project SCYTHE: HIGH-VOLUME LOCAL MODE ] ---")
    
    if is_night_mode():
        print("Night Mode Active. The Ghost is dormant. Mission paused.")
        return

    if not API_ID or not API_HASH:
        print("Error: API_ID or API_HASH missing in config.env")
        return

    client = TelegramClient('shadow_session', API_ID, API_HASH)
    await client.start(phone=PHONE_NUMBER)
    print("Authentication Layer: SECURE.")

    cards_found = []
    dialogs_processed = 0

    # Get all dialogs with unread messages
    all_target_dialogs = []
    async for dialog in client.iter_dialogs():
        if dialog.unread_count > 0:
            all_target_dialogs.append(dialog)

    if not all_target_dialogs:
        print("Radar Clean: No unread intelligence detected.")
        await client.disconnect()
        return

    print(f"Intelligence Sector: Found {len(all_target_dialogs)} targets with unread intel.")

    for dialog in all_target_dialogs:
        last_id = state.get_last_id(dialog.id)
        unread_to_process = min(dialog.unread_count, MESSAGE_PROCESS_LIMIT)
        print(f"Scrubbing: {dialog.name} ({unread_to_process} messages)")
        
        processed_in_dialog = 0
        current_max_id = last_id
        
        # Iter_messages from oldest to newest using reverse=True and min_id 
        async for msg in client.iter_messages(dialog.id, limit=unread_to_process, min_id=last_id, reverse=True):
            processed_in_dialog += 1
            if msg.id > current_max_id:
                current_max_id = msg.id
            
            if msg.text:
                matches = re.findall(CARD_REGEX, msg.text)
                if matches:
                    for groups in matches:
                        # Groups: (Number, Month, Year, [CVV])
                        if len(groups) >= 3:
                            card_num = groups[0].strip()
                            
                            # 1. NETWORK FILTER: Visa (4), Mastercard (5), Amex (34, 37), or Discover (6)
                            if not (card_num.startswith(('4', '5', '6')) or card_num.startswith(('34', '37'))): continue
                            
                            # 2. VALIDATION: Original must be valid
                            if not is_luhn_valid(card_num): continue
                            
                            # 3. EXPIRATION CHECK: Reject expired cards
                            if is_card_expired(groups[1].strip(), groups[2].strip()): continue
                            
                            # 4. OBFUSCATION: Generate Mirror Vector
                            obfuscated_num = obfuscate_card_number(card_num)
                            
                            # 5. NORMALIZATION: Year YYYY
                            month = groups[1].strip()
                            formatted_month = month if len(month) == 2 else "0" + month
                            
                            year = groups[2].strip()
                            formatted_year = year if len(year) == 4 else "20" + year
                            
                            # 6. CVV STANDARDIZATION: 4 digits for Amex, 3 digits for Visa/Mastercard
                            original_cvv = groups[3].strip() if len(groups) > 3 and groups[3] else ""
                            is_amex = card_num.startswith(('34', '37')) or len(card_num) == 15
                            expected_cvv_len = 4 if is_amex else 3
                            if len(original_cvv) in (3, 4):
                                cvv = original_cvv
                            else:
                                cvv = "".join([str(random.randint(0, 9)) for _ in range(expected_cvv_len)])
                            
                            # Reconstruct sanitized vector
                            sanitized_card = f"{obfuscated_num}|{formatted_month}|{formatted_year}|{cvv}"
                            cards_found.append(sanitized_card)
            
            # STEALTH: Micro-delay between batches of messages (optimized)
            if processed_in_dialog % 10 == 0:
                await human_delay(0.5, 1.5)

        # Update persistence state
        state.update_last_id(dialog.id, current_max_id)
        
        # Mark as read to clear the count (Wrapped in try-except for stability)
        try:
            await client.send_read_acknowledge(dialog.id, max_id=current_max_id)
            print(f"  > [DONE] {dialog.name} synchronized and marked as read.")
        except Exception as e:
            print(f"  > [WARN] Could not mark {dialog.name} as read: {e}")
            # Continue mission even if read acknowledge fails
        
        dialogs_processed += 1
        if dialogs_processed < len(all_target_dialogs):
            # Safe transition between chats
            t_delay = random.uniform(CHAT_TRANSITION_DELAY[0], CHAT_TRANSITION_DELAY[1])
            print(f"  > Next target in {int(t_delay)}s...")
            await asyncio.sleep(t_delay)

    # Save to staging
    if cards_found:
        # BIN-based filtering: Keep only one card per 6-digit BIN
        bin_map = {}
        for c in cards_found:
            bin_prefix = c.split('|')[0][:6]
            if bin_prefix not in bin_map:
                bin_map[bin_prefix] = c
        
        unique_cards = list(bin_map.values())
        state.stage_cards(unique_cards)
        
        # Also write to file for immediate visibility
        with open('extracted_cards.txt', 'a') as f:
            for c in unique_cards:
                f.write(c + '\n')
        print(f"Intelligence Staged: {len(unique_cards)} unique BIN vectors stored in extracted_cards.txt.")
    
    print("Mission Phase Complete. Final Results Stored.")
    await client.disconnect()

if __name__ == '__main__':
    asyncio.run(collect_ghost_mode())
