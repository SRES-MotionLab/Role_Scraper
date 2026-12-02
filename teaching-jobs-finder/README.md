# Teaching jobs near me

A free web app that finds teaching and school jobs within a chosen number of miles of a UK postcode, with filters for
role, phase, year group, QTS, subject, working pattern, pay, school type and more.

It runs entirely on free GitHub features:

- **GitHub Actions** runs a Python scraper once a day and saves the jobs to `docs/data/jobs.json`.
- **GitHub Pages** serves the search page in `docs/`. The page looks up the postcode, works out distances and
  filters the jobs in the visitor's browser.

## Where the jobs come from

| Source | Coverage | Notes |
|---|---|---|
| [Teaching Vacancies](https://teaching-vacancies.service.gov.uk) (DfE) | **All of England** | Official public API, Open Government Licence. Most state schools advertise here. |
| School websites | Areas listed in `config.json` | Each school's site within your areas is checked for a vacancies page, and job titles are pulled from it. Best effort: school sites vary a lot, so check the advert. |
| [Adzuna](https://developer.adzuna.com) | Areas in `config.json` | Optional, free API key. Pulls in adverts from many other UK job boards, agencies and trusts. |
| [Reed](https://www.reed.co.uk/developers) | Areas in `config.json` | Optional, free API key. |
| [Get Information About Schools](https://get-information-schools.service.gov.uk) | All of England | The DfE school register. Used to find school websites and to add phase, age range, school type and faith to each job. |

**Why can't the page scrape live when someone types a postcode?** Browsers block a web page from reading other
websites (CORS), and GitHub Pages can't run server code. So the crawling happens in a scheduled GitHub Action instead.
Teaching Vacancies jobs work for **any postcode in England**. School websites, Adzuna and Reed are only collected
for the areas in `config.json`, because crawling every school in the country each day would take too long.

## Set it up (about 10 minutes)

1. **Create a repository.** On GitHub, click **New repository**, name it (e.g. `teaching-jobs`), make it **Public**
   (Pages is free for public repos) and create it.
2. **Upload the files.** Click **Add file → Upload files**, drag in *everything inside* this folder (including the
   hidden `.github` folder), then **Commit**. If your computer hides the `.github` folder, click **Add file → Create
   new file**, type `.github/workflows/update-jobs.yml` as the name, and paste in the contents of that file.
3. **Set your area.** Open `config.json` on GitHub, click the pencil, and change the postcode and `radius_miles` under
   `areas`. You can list several areas. Commit the change.
4. **Let the Action save data.** Go to **Settings → Actions → General → Workflow permissions** and choose
   **Read and write permissions**, then save.
5. **Run it.** Go to the **Actions** tab, enable workflows if asked, choose **Update jobs** and click **Run workflow**.
   The first run usually takes 20–60 minutes because of the school-website crawl.
6. **Turn on the website.** Go to **Settings → Pages**, set **Source** to *Deploy from a branch*, choose branch `main`
   and folder `/docs`, and save. After a minute or two your app is at `https://<your-username>.github.io/<repo-name>/`.

The Action then runs every morning on its own. You can also run it from the Actions tab whenever you like.

### Optional: add Adzuna and Reed

1. Get free keys from <https://developer.adzuna.com> (App ID and App Key) and/or <https://www.reed.co.uk/developers>.
2. In your repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add
   `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and/or `REED_API_KEY`.

They're skipped automatically if the secrets aren't set.

## Filters available

- **Distance:** 1–60 miles, straight line from the postcode (or "use my location")
- **Keywords:** searches title, school, town, summary and subjects
- **Role type:** teacher, leadership, middle leadership (head of department, SENCo, TLR), teaching assistant/support,
  cover/supply, non-teaching
- **Phase:** nursery, primary, secondary, all-through, sixth form/FE, special/AP
- **Year group:** Nursery, Reception, Years 1–13, or key-stage shortcuts. Adverts that name a year group are
  matched directly. Optionally, adverts that don't name one are matched if the school teaches that year.
- **Qualifications:** QTS required, no QTS needed, suitable for ECTs, trainee/unqualified routes
- **Subject, working pattern** (full/part time, job share, term time), **contract** (permanent, fixed term, maternity cover)
- **Pay:** minimum salary, pay scales (MPS, UPS, leadership, unqualified, TLR, SEN allowance)
- **School:** type (academy, LA maintained, free, independent, special), faith, single-sex
- **SEN/SEND:** show only, or hide
- **Dates:** posted recently, closing date far enough away
- **Source**

Every search is kept in the page address, so you can bookmark or share it with **Copy link**. **Download CSV** exports
the current results.

## Changing things

- `config.json`: areas, how many schools to crawl, which sources to use
- `scraper/classify.py`: the keyword rules that work out role, year group, QTS and so on
- `scraper/sources/school_sites.py`: how school websites are crawled
- `docs/`: the web page (`index.html`, `style.css`, `app.js`)

Run the tests with `pip install -r requirements.txt pytest` and then `python -m pytest tests`.
Run the scraper on your own computer with `python scraper/run.py`.

## Good to know

- The crawler identifies itself, follows each site's `robots.txt`, visits each school at most a few pages a day, and
  skips links that go to Teaching Vacancies, since the API already covers those.
- Sites such as TES, Eteach and Guardian Jobs are not scraped directly. Commercial job boards generally don't allow
  scraping in their terms and actively block it. Adzuna's free API covers many adverts that appear on other boards.
- Teaching Vacancies and GIAS only cover **England**. For Scotland, Wales and Northern Ireland you'd rely on
  Adzuna/Reed and the school-website crawl. GIAS doesn't list those schools, so the crawl won't find them either.
- GitHub pauses scheduled Actions on repos with no activity for 60 days. If the jobs stop updating, re-enable the
  workflow on the Actions tab.
- Year group, QTS and similar labels are worked out from the advert text, so they're a guide. Always read the advert.
