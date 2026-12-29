# Inventory Heatmap

A dashboard that shows how long the stock of medicines, food and other essentials will last. It is made for
hospitals, ration shops and NGOs that look after many places at once.

It answers three questions:

1. **Where are we in trouble?** A heatmap shows the days of stock left for every place and item.
2. **What runs out soon?** Early warnings come before the shelf is empty.
3. **What should we order first, and how much?** A list with amounts that you can download and open in Excel.

![Heatmap of the sample data: places on the left, items on top, days of stock left in each box](docs/heatmap.png)

*The picture shows the sample data. The places and the numbers are made up.*

## Try it on your computer

You need [Python](https://www.python.org/downloads/) 3.11 or newer, and [Git](https://git-scm.com/downloads).

```bash
git clone https://github.com/MrBKiran/Inventory-Heatmap.git
cd Inventory-Heatmap
python -m venv .venv
```

Switch the environment on. On Windows:

```bash
.venv\Scripts\activate
```

On a Mac or Linux:

```bash
source .venv/bin/activate
```

Then install the packages and start the dashboard:

```bash
pip install -r requirements.txt
streamlit run app.py
```

Your browser opens the dashboard with sample data. Things to try:

- Look at **District Hospital, Insulin vials**. The box is red with a 0.
- Open **Stock files**, add `sample_data/stock_new_day.csv` and save it. A delivery of insulin arrived that day, so
  the box is not red any more.
- In **What to order**, tick a row and save it. It leaves the list, and you find it again under **Orders**.

To start again from the beginning, stop the app and delete the file `sample.db`.

## Use your own stock

Copy `.env.example` to a new file called `.env`, and change these two lines:

```
USE_SAMPLE_DATA=no
DATABASE_URL=sqlite:///stock.db
```

Start the app again. It is empty now, because sample data and real data never share a database.
Open **Stock files** and add your files.

**Daily stock** needs one line for every place, item and day:

| Column | What it is | Example |
|---|---|---|
| stock_date | The day, year first or day first | 2026-12-28 or 28-12-2026 |
| location | The place | City Hospital |
| item | The item | ORS sachets |
| opening_stock | Stock in the morning | 1200 |
| received | Came in that day | 0 |
| issued | Given out that day | 115 |
| closing_stock | Counted in the evening | 1085 |
| lead_time_days | Days a delivery takes | 3 |

**Items** is a second, optional file with the columns `item`, `category`, `unit`, `pack_size` and `is_critical`
(yes or no). Look at [sample_data/items.csv](sample_data/items.csv) for an example.

The app checks every line. It uses the good ones, and it shows you the others with the reason. If you send a
corrected file, its lines replace the old ones.

Other systems can load a file without the dashboard:

```bash
python manage.py load-stock path/to/file.csv
```

## Put it on a server for a team

You need a server with [Docker](https://docs.docker.com/engine/install/). The app runs next to its own PostgreSQL
database, which is made for many people working at the same time.

**1. Get the code and make the settings file.**

```bash
git clone https://github.com/MrBKiran/Inventory-Heatmap.git
cd Inventory-Heatmap
cp .env.example .env
```

Open `.env` and set `POSTGRES_PASSWORD` to a long password with only letters and numbers.

**2. Start it.**

```bash
docker compose up -d --build
```

The dashboard now runs at `http://localhost:8501`, and only the server itself can open it. That is on purpose. Do the
next two steps before you let other people in.

**3. Switch on sign-in.** The app uses a sign-in service that your team already has, so it never sees a password.
With Google it works like this:

1. In the [Google Cloud console](https://console.cloud.google.com/apis/credentials), make an *OAuth client ID* for a
   *Web application*. As the redirect address, write `https://YOUR-ADDRESS/oauth2callback`.
2. Make the file `.streamlit/secrets.toml` with what Google gives you:

   ```toml
   [auth]
   redirect_uri = "https://YOUR-ADDRESS/oauth2callback"
   cookie_secret = "a long random text that you make up"
   client_id = "..."
   client_secret = "..."
   server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
   ```

3. In `.env`, set `REQUIRE_LOGIN=yes` and list who may come in, for example
   `ALLOWED_EMAILS=asha@example.org,@clinic.example`.

**4. Switch on https.** Point your web address to the server, set `DOMAIN` in `.env` to that address, and run:

```bash
docker compose --profile https up -d
```

**Looking after it**

| What | Command |
|---|---|
| See the log | `docker compose logs app` |
| Find an error by its code | `docker compose logs app \| grep THE-CODE` |
| Make a backup | `docker compose exec -T database pg_dump -U stock --clean --if-exists stock > backup.sql` |
| Put a backup back | `docker compose exec -T database psql -U stock stock < backup.sql` |
| Get a newer version | `git pull`, then `docker compose up -d --build` |

Make a backup every day and keep it on another computer.

You can also run the `Dockerfile` at a hosting service. Give it `USE_SAMPLE_DATA=no` and the `DATABASE_URL` of a
PostgreSQL database.

## How the numbers are worked out

- **Use per day** is the average of the last 7 days or of the last 28 days, whichever is higher. We skip days when the
  shelf was empty, because "nothing given out" then does not mean "nobody needed it".
- **Days left** is the stock divided by the use per day.
- **Health** compares the days left with the time a delivery takes:

  | Word | When | What to do |
  |---|---|---|
  | Out of stock | The last count was zero | Act now |
  | Urgent | Runs out before a new delivery can arrive, or within 3 days | Act now |
  | Low | Less than the delivery time plus 7 spare days | Order |
  | Healthy | Anything else | Nothing |
  | Too much | More than 90 days of stock | Think about sharing it |
  | Not used | Nobody used it on the last 28 days with stock | Ask why |

- **Order amount** fills the shelf for the delivery time, plus 7 spare days, plus 14 days. We take away what is there
  and what is on the way, and round up to full packs.

**An example from the sample data.** City Hospital has 181 amoxicillin capsules. It used 254.3 a day in the last week
and 242.0 a day over 28 days, so we take 254.3. The stock lasts 181 ÷ 254.3 = 0.7 days, and a delivery takes 5 days, so
it is **Urgent**. The shelf needs 254.3 × (5 + 7 + 14) = 6,611. Take away the 181 that are there, and 6,430 are
missing. The capsules come in packs of 100, so the order is **6,500**.

You can change the 3, 7, 14 and 90 days in `.env`.

## How the code is organised

```
app.py                  starts the dashboard and shows the menu
manage.py               loads files from the command line
stock/                  the thinking, without any screens
  calculations.py         days left, health, order amounts   <- start reading here
  import_file.py          checks the files that people send
  database.py             saves and reads everything
  placing_orders.py       turns ticked rows into orders
  export.py               makes the file for the buying team
  sample.py               fills the practice database
  settings.py, logs.py    settings from outside the code, and the log
screens/                what people see, one file for each screen
sample_data/            made-up data, and the script that makes it
tests/                  small examples that check the code
```

**Why it is built like this**

- *SQLite on a laptop, PostgreSQL on a server.* You can try it without installing a database, and a team gets one
  that is safe with many people. The tests run on both.
- *One counter in the database.* Every change adds one to it. This makes people who save at the same moment wait for
  each other, and it tells the dashboard when to work out the numbers again.
- *Placed orders are written down.* Without that, the app would suggest the same order again every day until the
  delivery comes.

## Work on the code

```bash
pip install -r requirements-dev.txt
python -m pytest
ruff check .
```

GitHub runs the same checks on every push, on SQLite and on PostgreSQL.

## Good to know

- The app has only been used with made-up data so far. Compare its warnings with what your store keepers see before you
  rely on them.
- It cannot foresee holidays, seasons or a new illness. It notices a change only when people start to use more.
- It does not know when medicine or food goes out of date.
- It writes orders down, but it does not send them to a supplier.
- With 50 places, 80 items and 150 days (600,000 made-up lines), the first page took about 3 seconds after new data
  came in, and well under a second after that. This was on a computer with 4 processors.
- Sign-in was tested with a stand-in for a sign-in service, not with Google itself.
