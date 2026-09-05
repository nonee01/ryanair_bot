#!/usr/bin/env python3
"""
Ryanair Flight Price Checker - Agadir to Fez
A beautiful CLI tool to check flight prices
"""

import argparse
import requests
from datetime import datetime, timedelta
import sys
import os

import browser_fetch


# ANSI color codes
class C:
    # Colors
    BLACK = '\033[30m'
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    WHITE = '\033[97m'
    
    # Styles
    BOLD = '\033[1m'
    DIM = '\033[2m'
    ITALIC = '\033[3m'
    UNDERLINE = '\033[4m'
    
    # Background
    BG_GREEN = '\033[42m'
    BG_YELLOW = '\033[43m'
    BG_BLUE = '\033[44m'
    BG_MAGENTA = '\033[45m'
    BG_CYAN = '\033[46m'
    
    # Reset
    R = '\033[0m'


def supports_color():
    """Check if terminal supports colors"""
    if os.getenv('NO_COLOR'):
        return False
    if os.getenv('FORCE_COLOR'):
        return True
    return hasattr(sys.stdout, 'isatty') and sys.stdout.isatty()


# Disable colors if not supported
if not supports_color():
    for attr in dir(C):
        if not attr.startswith('_'):
            setattr(C, attr, '')


def print_banner():
    """Print the header banner"""
    print()
    print(f"{C.CYAN}{C.BOLD}Ryanair flight checker{C.R}  {C.WHITE}{C.BOLD}AGADIR{C.R} {C.DIM}(AGA){C.R} {C.DIM}->{C.R} {C.WHITE}{C.BOLD}FEZ{C.R} {C.DIM}(FEZ){C.R}")
    print()


def print_loading():
    """Print loading message"""
    print(f"  {C.DIM}fetching prices from Ryanair...{C.R}")


def print_error(message):
    """Print error message"""
    print()
    print(f"  {C.RED}{C.BOLD}error:{C.R} {C.WHITE}{message}{C.R}")
    print()


def print_no_flights(price_limit=None):
    """Print no flights message"""
    print()
    if price_limit:
        msg = f"no flights found under {price_limit:.0f} MAD"
    else:
        msg = "no flights available for this period"
    print(f"  {C.YELLOW}{msg}{C.R}")
    print()


def flight_duration(fare):
    """Actual duration from the departure/arrival timestamps, not a guess."""
    dep, arr = fare.get('departureDate'), fare.get('arrivalDate')
    if not dep or not arr:
        return None
    delta = datetime.fromisoformat(arr) - datetime.fromisoformat(dep)
    mins = int(delta.total_seconds() // 60)
    return f"{mins // 60}h {mins % 60:02d}min"


def price_color(price, lowest_price):
    """Get color based on price"""
    if price == lowest_price:
        return C.GREEN
    elif price <= lowest_price * 1.1:  # Within 10% of lowest
        return C.CYAN
    elif price <= lowest_price * 1.25:  # Within 25% of lowest
        return C.YELLOW
    else:
        return C.WHITE


def format_price_bar(price, lowest_price, max_price):
    """Create a visual price bar"""
    if max_price == lowest_price:
        return ""
    
    # Calculate bar length (max 20 chars)
    ratio = (price - lowest_price) / (max_price - lowest_price)
    bar_len = int(ratio * 15)
    
    if price == lowest_price:
        return f"{C.GREEN}{'█' * 1}{C.R}"
    else:
        return f"{C.DIM}{'░' * bar_len}{C.R}"


def get_flights(days: int = 60, specific_date: str = None):
    """Fetch flight prices from Ryanair API"""
    session = requests.Session()
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept': 'application/json',
    })
    
    if specific_date:
        start_date = specific_date
        end_date = specific_date
    else:
        start_date = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
        end_date = (datetime.now() + timedelta(days=days)).strftime('%Y-%m-%d')
    
    url = 'https://www.ryanair.com/api/farfnd/v4/oneWayFares/AGA/FEZ/cheapestPerDay'
    params = {'outboundDateFrom': start_date, 'outboundDateTo': end_date}
    
    try:
        response = session.get(url, params=params, timeout=15)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        print_error(f"Connection failed: {str(e)[:30]}")
        sys.exit(1)


def format_seat_detail(d: dict) -> str:
    seats = f"{d['seats_left']} left" if d['seats_left'] is not None else "not low"
    return f"{C.DIM}flight{C.R} {C.WHITE}{d['num']}{C.R}   {C.DIM}seats:{C.R} {C.WHITE}{seats}{C.R}"


def fetch_detail_for_dates(origin: str, destination: str, dates: list):
    """Batch-fetch flight number/seats-left/exact fare for every date, one
    browser launch total. Prints a progress line as it goes -- each date is
    a real navigation (~3s once the browser is warm), there's no faking that
    away, so the wait should at least be visible rather than a dead pause.
    Returns {date: {num, seats_left, fare}}, missing a key wherever Ryanair
    didn't answer for that date."""
    print(f"  {C.DIM}fetching seat data for {len(dates)} flight(s)...{C.R}")

    def progress(date, ok):
        mark = f"{C.GREEN}." if ok else f"{C.RED}x"
        sys.stdout.write(f"{mark}{C.R}")
        sys.stdout.flush()

    try:
        raw = browser_fetch.fetch_batch(origin, destination, dates, on_progress=progress)
    except Exception as e:
        print(f"\n  {C.DIM}(seat data unavailable: {str(e)[:60]}){C.R}")
        return {}
    print()

    out = {}
    for date_out, availability in raw.items():
        if not availability:
            continue
        flights = browser_fetch.flights_for_date(availability, date_out)
        if not flights:
            continue
        fl = flights[0]
        left = fl.get('faresLeft', -1)
        fares = fl.get('regularFare', {}).get('fares', [])
        out[date_out] = {
            'num': fl.get('flightNumber', 'N/A'),
            'seats_left': left if left >= 0 else None,
            'fare': fares[0]['amount'] if fares else None,
        }
    return out


def display_flights(data, show_all: bool = True, price_limit: float = None,
                     fetch_detail: bool = False):
    """Display flight prices with beautiful formatting"""
    
    fares = data.get('outbound', {}).get('fares', [])
    valid_fares = [f for f in fares if f and f.get('price') and not f.get('unavailable')]
    
    # Apply price limit filter if specified
    if price_limit is not None:
        valid_fares = [f for f in valid_fares if f['price']['value'] <= price_limit]
        if not valid_fares:
            print_no_flights(price_limit)
            return
        print(f"  {C.DIM}filtering: prices <= {C.WHITE}{price_limit:.0f} MAD{C.R}")
        print()
    
    if not valid_fares:
        print_no_flights()
        return
    
    # Sort by price to find lowest
    valid_fares.sort(key=lambda x: x['price']['value'])
    lowest = valid_fares[0]
    highest = valid_fares[-1] if len(valid_fares) > 1 else lowest
    lowest_price = lowest['price']['value']
    highest_price = highest['price']['value']

    detail = {}
    if fetch_detail:
        dates = sorted({f['day'] for f in valid_fares if show_all} | {lowest['day']})
        detail = fetch_detail_for_dates('AGA', 'FEZ', dates)
        print()

    # Display best price box
    lowest_day = datetime.strptime(lowest['day'], '%Y-%m-%d').strftime('%A')
    dep = lowest['departureDate'][11:16] if lowest.get('departureDate') else 'N/A'
    arr = lowest['arrivalDate'][11:16] if lowest.get('arrivalDate') else 'N/A'

    dur = flight_duration(lowest)
    print(f"  {C.GREEN}{C.BOLD}best price: {lowest_price:.2f} MAD{C.R}")
    print(f"  {C.DIM}{lowest['day']} ({lowest_day}){C.R}  {C.WHITE}{dep}{C.R} {C.DIM}->{C.R} {C.WHITE}{arr}{C.R}" + (f" {C.DIM}({dur}){C.R}" if dur else ""))
    if lowest['day'] in detail:
        print(f"  {format_seat_detail(detail[lowest['day']])}")
    elif fetch_detail:
        print(f"  {C.DIM}(seat data unavailable for this date){C.R}")
    print()

    if show_all and len(valid_fares) > 1:
        # Statistics
        avg_price = sum(f['price']['value'] for f in valid_fares) / len(valid_fares)
        
        print(f"  {C.GREEN}lowest{C.R} {C.WHITE}{lowest_price:.2f} MAD{C.R}   {C.RED}highest{C.R} {C.WHITE}{highest_price:.2f} MAD{C.R}   {C.CYAN}average{C.R} {C.WHITE}{avg_price:.2f} MAD{C.R}   {C.DIM}{len(valid_fares)} flights{C.R}")
        print()

        # All flights table
        print(f"  {C.WHITE}{C.BOLD}all flights{C.R}")
        header = "date         day   time          duration   price" + ("             seats" if detail else "")
        print(f"  {C.DIM}{header}{C.R}")

        # Sort by date for display
        by_date = sorted(valid_fares, key=lambda x: x['day'])
        for fare in by_date:
            p = fare['price']['value']
            dep = fare['departureDate'][11:16] if fare.get('departureDate') else 'N/A'
            arr = fare['arrivalDate'][11:16] if fare.get('arrivalDate') else 'N/A'
            dur = flight_duration(fare) or 'N/A'
            day_name = datetime.strptime(fare['day'], '%Y-%m-%d').strftime('%a')

            # Mark price rank with a plain glyph, not the row's price color.
            if p == lowest_price:
                marker = f"{C.GREEN}*{C.R}"
            elif p <= lowest_price * 1.1:
                marker = f"{C.CYAN}+{C.R}"
            else:
                marker = f"{C.DIM}.{C.R}"
            color = price_color(p, lowest_price)

            bar = format_price_bar(p, lowest_price, highest_price)

            row = f"  {marker} {C.WHITE}{fare['day']}{C.R}  {C.DIM}{day_name:<4}{C.R}  {C.WHITE}{dep}{C.R}{C.DIM}-{C.R}{C.WHITE}{arr}{C.R}  {C.DIM}{dur:<9}{C.R}  {color}{C.BOLD}{p:>7.2f}{C.R} {C.DIM}MAD{C.R} {bar}"
            if detail:
                d = detail.get(fare['day'])
                seats = (f"{d['seats_left']} left" if d['seats_left'] is not None else "not low") if d else "n/a"
                row += f"  {C.DIM}{seats}{C.R}"
            print(row)

        print()
        print(f"  {C.DIM}legend:{C.R} {C.GREEN}*{C.R} {C.DIM}best{C.R}  {C.CYAN}+{C.R} {C.DIM}within 10% of best{C.R}  {C.DIM}. regular{C.R}")
    
    print()


def main():
    parser = argparse.ArgumentParser(
        description=f'{C.CYAN}Ryanair flight price checker{C.R}, Agadir (AGA) -> Fez (FEZ)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f'''
{C.CYAN}flight schedule:{C.R}
  Saturdays:  09:35 -> 10:55 (1h 20min)
  Tuesdays:   10:05 -> 11:25 (1h 20min)

{C.CYAN}examples:{C.R}
  {C.GREEN}%(prog)s{C.R}                    {C.DIM}# all flights for next 60 days{C.R}
  {C.GREEN}%(prog)s -d 30{C.R}              {C.DIM}# flights for next 30 days{C.R}
  {C.GREEN}%(prog)s --date 2025-12-20{C.R}  {C.DIM}# check specific date{C.R}
  {C.GREEN}%(prog)s -l{C.R}                 {C.DIM}# show only lowest price{C.R}
  {C.GREEN}%(prog)s -m 200{C.R}             {C.DIM}# flights under 200 MAD{C.R}
  {C.GREEN}%(prog)s -d 30 -m 150{C.R}       {C.DIM}# under 150 MAD in next 30 days{C.R}

{C.CYAN}price legend:{C.R}
  {C.GREEN}*{C.R} lowest price    {C.CYAN}+{C.R} within 10%%    {C.DIM}.{C.R} regular price
'''
    )
    
    parser.add_argument(
        '--days', '-d',
        type=int,
        default=60,
        metavar='N',
        help='Number of days to search (default: 60)'
    )
    
    parser.add_argument(
        '--date',
        type=str,
        metavar='DATE',
        help='Check specific date (YYYY-MM-DD)'
    )
    
    parser.add_argument(
        '--lowest', '-l',
        action='store_true',
        help='Show only the lowest price'
    )
    
    parser.add_argument(
        '--limit', '--max-price', '-m',
        type=float,
        metavar='PRICE',
        help='Max price filter (in MAD)'
    )
    
    parser.add_argument(
        '--no-color',
        action='store_true',
        help='Disable colored output'
    )

    parser.add_argument(
        '--no-detail',
        action='store_true',
        help="Skip the browser lookup for flight number/seats-left/exact fare "
             "on the best-price flight (faster, less info)"
    )

    args = parser.parse_args()
    
    # Disable colors if requested
    if args.no_color:
        for attr in dir(C):
            if not attr.startswith('_'):
                setattr(C, attr, '')
    
    # Print banner
    print_banner()
    
    # Validate date format if provided
    if args.date:
        try:
            datetime.strptime(args.date, '%Y-%m-%d')
        except ValueError:
            print_error("Invalid date format. Use YYYY-MM-DD")
            sys.exit(1)
    
    # Show search info
    if args.date:
        print(f"  {C.DIM}searching for:{C.R} {C.WHITE}{args.date}{C.R}")
    else:
        print(f"  {C.DIM}searching next{C.R} {C.WHITE}{args.days}{C.R} {C.DIM}days...{C.R}")
    
    print_loading()
    print()
    
    # Fetch and display flights
    data = get_flights(days=args.days, specific_date=args.date)
    display_flights(data, show_all=not args.lowest, price_limit=args.limit,
                     fetch_detail=not args.no_detail)


if __name__ == '__main__':
    main()
