import re
import random

CARD_REGEX = r'(\d{14,16}\|\d{1,2}\|\d{2,4}(?:\|\d{3,4})?\|?)'

def inject_cvv(text):
    matches = re.findall(CARD_REGEX, text)
    results = []
    for card in matches:
        parts = card.split('|')
        if len(parts) >= 3:
            # Year normalization
            year = parts[2].strip()
            if len(year) == 2:
                parts[2] = "20" + year
            
            # CVV Injection Logic
            if len(parts) < 4 or not parts[3].strip():
                injected_cvv = "".join([str(random.randint(0, 9)) for _ in range(3)])
                if len(parts) < 4:
                    parts.append(injected_cvv)
                else:
                    parts[3] = injected_cvv
            
            # Finalize vector
            card = "|".join([p.strip() for p in parts if p.strip()]) 
        results.append(card)
    return results

def test_injection():
    test_cases = [
        "4539123456781234|12|25",        # Missing CVV
        "5105105105105105|01|2028|",    # Empty CVV after pipe
        "4000123456789012|05|24|123",   # Already has CVV
        "378282246310005|10|30"         # 15 digits (Amex)
    ]
    for tc in test_cases:
        res = inject_cvv(tc)
        assert len(res) == 1
        parts = res[0].split('|')
        assert len(parts) == 4
        assert len(parts[2]) == 4  # Year YYYY
        assert len(parts[3]) in (3, 4)  # CVV

if __name__ == '__main__':
    test_injection()
    print("CVV injection tests passed.")
