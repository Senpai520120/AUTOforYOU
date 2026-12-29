#!/bin/sh
# Backup rotation (task 7.4). A pure function with no disk or network access:
#   rotate.sh plan KEEP_DAILY KEEP_WEEKLY KEEP_MONTHLY < labels
# Labels (YYYY-MM-DD_HHMM) are read from stdin, the labels to DELETE go to stdout.
# Kept: the last KEEP_DAILY days (of several copies in one day - the latest one),
# the last KEEP_WEEKLY Sundays and KEEP_MONTHLY copies made on the 1st day of a month.
# Lines that do not look like a label are ignored (nothing foreign gets deleted).
set -eu

usage() {
    echo "Usage: rotate.sh plan KEEP_DAILY KEEP_WEEKLY KEEP_MONTHLY < labels" >&2
    exit 2
}

if [ "$#" -ne 4 ] || [ "$1" != "plan" ]; then
    usage
fi
for n in "$2" "$3" "$4"; do
    case "$n" in
        '' | *[!0-9]*) echo "rotate.sh: retention must be a non-negative number, got '$n'" >&2; exit 2 ;;
    esac
done

grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{4}$' | sort -r | awk -v kd="$2" -v kw="$3" -v km="$4" '
{
    stamp = $0
    day = substr(stamp, 1, 10)
    if (day == prev_day) { print stamp; next }   # not the last copy of this day
    prev_day = day
    y = substr(day, 1, 4) + 0; m = substr(day, 6, 2) + 0; d = substr(day, 9, 2) + 0
    if (m < 3) { y -= 1; m += 12 }
    c = int(y / 100); yy = y % 100
    dow = (d + int(13 * (m + 1) / 5) + yy + int(yy / 4) + int(c / 4) + 5 * c) % 7   # 1 = Sunday
    keep = 0
    if (nd < kd) { nd++; keep = 1 }
    if (dow == 1 && nw < kw) { nw++; keep = 1 }
    if (d == 1 && nm < km) { nm++; keep = 1 }
    if (!keep) print stamp
}'
