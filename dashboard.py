import os
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO

def generate_dashboard(balance_usd, open_positions, unrealized_pnl, pnl_pct, position_value) -> BytesIO:
    BG_COLOR, BOX_BG, BORDER_COLOR, TEXT_WHITE, TEXT_GREEN = (5,10,5), (15,25,15), (0,255,50), (255,255,255), (0,255,100)
    img = Image.new("RGB", (800, 600), BG_COLOR); draw = ImageDraw.Draw(img)
    try:
        font_title = ImageFont.truetype("arialbd.ttf", 50)
        font_large = ImageFont.truetype("arialbd.ttf", 40)
        font_med = ImageFont.truetype("arial.ttf", 25)
    except IOError:
        font_title = font_large = font_med = ImageFont.load_default()

    draw.text((50, 30), "FLASH", fill=TEXT_WHITE, font=font_title)
    draw.text((250, 30), "⚡", fill=TEXT_GREEN, font=font_title)
    draw.text((650, 40), "● Online", fill=TEXT_GREEN, font=font_med)

    def _draw_box(coords): draw.rounded_rectangle(coords, radius=20, fill=BOX_BG, outline=BORDER_COLOR, width=3)

    _draw_box((50, 120, 380, 250)); draw.text((80, 140), "Total Balance", fill=TEXT_WHITE, font=font_med); draw.text((80, 180), f"${balance_usd:.2f}", fill=TEXT_WHITE, font=font_large)
    _draw_box((420, 120, 750, 250)); draw.text((450, 140), "Open Positions", fill=TEXT_WHITE, font=font_med); draw.text((450, 180), f"{open_positions:02d}", fill=TEXT_WHITE, font=font_large)
    
    _draw_box((50, 280, 380, 410)); draw.text((80, 300), "Unrealized PnL", fill=TEXT_WHITE, font=font_med)
    pnl_color = TEXT_GREEN if unrealized_pnl >= 0 else (255, 50, 50)
    draw.text((80, 340), f"${unrealized_pnl:.2f}", fill=pnl_color, font=font_large); draw.text((80, 380), f"({pnl_pct:+.2f}%)", fill=pnl_color, font=font_med)
    
    _draw_box((420, 280, 750, 410)); draw.text((450, 300), "Position Value", fill=TEXT_WHITE, font=font_med); draw.text((450, 340), f"${position_value:.2f}", fill=TEXT_WHITE, font=font_large)
    
    buf = BytesIO(); img.save(buf, format="PNG"); buf.seek(0); return buf
