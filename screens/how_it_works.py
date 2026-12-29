"""Explains every number, so nobody has to trust the dashboard blindly."""

import streamlit as st

from screens.shared import get_settings

rules = get_settings().rules

st.title("How it works")
st.markdown(f"""
#### Use per day
We look at the days when there was something on the shelf. On an empty day nothing is given out, but that does
not mean nobody needed it. We take the average of the last 7 such days and of the last 28 such days, and use the
**higher** one. That way a sudden rise shows up quickly.

#### Days left
`stock now ÷ use per day`. If the last count is a few days old, we first take away the use since then.

#### Health
| Word | What it means |
|---|---|
| Out of stock | The last count was zero. |
| Urgent | It runs out before a delivery ordered today would arrive, or within {rules.urgent_days} days. |
| Low | It lasts less than the delivery time plus {rules.safety_days} spare days. Time to order. |
| Healthy | Nothing to do. |
| Too much | More than {rules.too_much_days} days of stock. Some may go to waste. |
| Not used | There is stock, but nobody used it on the last 28 days with stock. |

#### How much to order
`use per day × (delivery days + {rules.safety_days} spare days + {rules.order_covers_days} days)
− stock now − what is on the way`, rounded **up** to full packs.

We only suggest an order when stock, with what is on the way, is not enough for the delivery days plus
{rules.safety_days} spare days.

#### What to order first
1. **Act today:** a critical item that is out of stock or urgent.
2. **Act this week:** any other item that is out of stock or urgent.
3. **Next normal order:** items that are low.

#### What this cannot see
- It does not know about holidays, seasons or a new illness until people start to use more.
- On a day when the shelf went empty, we only see what was given out, not how many people were turned away.
- It does not know when medicine or food goes out of date.
- It trusts the counts in the files. The Stock files page shows counts that do not add up.

It helps a person decide. It should not order anything by itself.
""")
