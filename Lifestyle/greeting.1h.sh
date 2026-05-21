#!/bin/bash

# <bitbar.title>Greeting</bitbar.title>
# <bitbar.version>v1.0</bitbar.version>
# <bitbar.author>Vorflux</bitbar.author>
# <bitbar.author.github>vorflux</bitbar.author.github>
# <bitbar.desc>Displays a time-based greeting in the menu bar.</bitbar.desc>
# <bitbar.image>https://example.com/greeting.png</bitbar.image>
# <bitbar.dependencies>bash</bitbar.dependencies>

HOUR=$(date +%H)

if [ "$HOUR" -lt 12 ]; then
  GREETING="Good Morning"
  EMOJI="☀️"
elif [ "$HOUR" -lt 17 ]; then
  GREETING="Good Afternoon"
  EMOJI="🌤"
else
  GREETING="Good Evening"
  EMOJI="🌙"
fi

echo "$EMOJI $GREETING"
echo "---"
echo "Current time: $(date '+%I:%M %p')"
echo "Have a great day! | color=green"
