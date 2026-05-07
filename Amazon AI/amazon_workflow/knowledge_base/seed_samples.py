# -*- coding: utf-8 -*-
"""Seed samples for the demo.

Four hand-curated examples across 2 leaves, chosen to hit both ends of the
rubric so retrieval actually returns something useful:
  wireless_carplay:   1 golden (iShare-style), 1 anti (vnilrgle-style spec dump)
  kids_gps_tracker:   1 golden, 1 anti

These stand in for "real scraper output" until Stage 5 starts feeding the KB.
"""

SEEDS = [
    {
        "leaf": "wireless_carplay",
        "label_override": "golden_sample",
        "score_override": 9.3,
        "sample": {
            "asin": "B0SEED001",
            "source": "seed_manual_curation",
            "title": "iShare Wireless CarPlay Adapter for iPhone, Converts Wired to Wireless CarPlay for Commute, Airport, and Classroom Use, Plug-and-Play Dongle Compatible with iPhone 15 and iPad Pro",
            "bullets": [
                "HANDS-FREE COMMUTE - Lets you answer calls and follow navigation the moment you sit in the car, so you can focus on traffic instead of fumbling with cables.",
                "MULTI-SCENARIO READY - Works across commute, business travel, and classroom demos — pairs once and reconnects automatically whenever your iPhone is nearby.",
                "STABLE CONNECTION - Built with aerospace-grade chipset for crystal clear audio and no-drop handoff between Apple Maps, Spotify, and Siri.",
                "UNIVERSAL FIT - Plugs into any factory CarPlay port and supports recent iPhone models including iPhone 15 and iPad Pro running iOS 17.",
                "PEACE OF MIND - Designed for drivers who want effortless pairing without root access or phone modifications."
            ],
            "aplus_highlights": ["multi-scenario persona", "emotional benefit framing"],
        },
    },
    {
        "leaf": "wireless_carplay",
        "label_override": "anti_pattern",
        "score_override": 4.2,
        "sample": {
            "asin": "B0SEED002",
            "source": "seed",
            "title": "vnilrgle Wireless CarPlay Dongle, 2.4GHz+5GHz Dual Band, BT5.0, USB-A, 12V-24V, Plug Play, Tracker Finder Locator Finder Tracker Adapter Tracker",
            "bullets": [
                "SPEC: 2.4GHz, 5GHz, BT5.0, USB-A, 12V, 24V, plug-and-play, tracker, finder, locator, dongle, adapter.",
                "SPEC: Supports iPhone 6s, iPhone 7, iPhone 8, iOS 14, iOS 15.",
                "SPEC: 60g, 45mm, black plastic, CE/FCC, 1 year.",
                "SPEC: Tracker, finder, locator, tracker, finder, locator.",
                "GUARANTEE: Lifetime Warranty and 100% Satisfaction or Full Refund."
            ],
            "aplus_highlights": ["keyword stuffing", "banned warranty language"],
        },
    },
    {
        "leaf": "kids_gps_tracker",
        "label_override": "golden_sample",
        "score_override": 9.1,
        "sample": {
            "asin": "B0SEED003",
            "source": "seed",
            "title": "PeaceKeeper Kids GPS Tracker Watch with Real-Time Location, SOS Button, and Two-Way Calling for School Commute, Playground, and Family Travel",
            "bullets": [
                "PEACE OF MIND AT SCHOOL - Lets you see your child's location in real time so you can focus on work while they walk home from school.",
                "ONE-BUTTON SOS - In an emergency your child presses one button and instantly calls up to three family contacts — no more panic in an unfamiliar playground.",
                "MULTI-SCENARIO DESIGN - Works across school commute, after-school pickup, family travel, and camping trips with long battery life.",
                "KID-FRIENDLY FIT - Lightweight band sized for children with a comfortable silicone strap and splash-resistant build.",
                "EFFORTLESS SETUP - Pairs with the companion app in minutes so parents of any age can track without technical setup."
            ],
            "aplus_highlights": ["parent emotional hook", "scenario coverage"],
        },
    },
    {
        "leaf": "kids_gps_tracker",
        "label_override": "anti_pattern",
        "score_override": 3.5,
        "sample": {
            "asin": "B0SEED004",
            "source": "seed",
            "title": "GenericBrand GPS Tracker!!! Best Tracker Ever, #1 Locator, Tracker Tracker Tracker Finder Finder Finder",
            "bullets": [
                "GPS, GSM, WIFI, LBS, BT5.0, 400mAh, IP67, 40g, 45mm, ABS, silicone.",
                "Supports 2G, 3G, Android 4, iOS 9, iOS 10.",
                "Tracker, tracker, tracker, finder, finder, finder.",
                "Money Back Guarantee, Lifetime Warranty, 100% Satisfaction.",
                "Best-in-class, Premium, Revolutionary."
            ],
            "aplus_highlights": ["banned symbols", "root-word repetition", "promotional claims"],
        },
    },
]
