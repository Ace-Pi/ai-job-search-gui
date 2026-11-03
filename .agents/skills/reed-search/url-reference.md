# Reed Jobseeker API reference

Official documentation: <https://www.reed.co.uk/developers/Jobseeker>

## Endpoints

| Purpose | Method | Endpoint |
|---------|--------|----------|
| Search job listings | GET | `https://www.reed.co.uk/api/1.0/search` |
| Fetch one job | GET | `https://www.reed.co.uk/api/1.0/jobs/{jobId}` |

## Authentication

Send HTTP Basic authentication with `REED_API_TOKEN` as the username and an
empty password. The CLI reads the key from the environment; never put it in
arguments, logs, examples, or fixtures.

## Search parameters

| Parameter | Meaning |
|-----------|---------|
| `keywords` | Keyword search |
| `locationName` | Location name |
| `distanceFromLocation` | Radius in miles; default is 10 |
| `permanent`, `contract`, `temp` | Employment-type filters |
| `partTime`, `fullTime` | Working-hours filters |
| `minimumSalary`, `maximumSalary` | Salary limits |
| `postedByRecruitmentAgency`, `postedByDirectEmployer` | Poster-type filters |
| `graduate` | Graduate-role filter |
| `resultsToTake` | Results to return, maximum 100 |
| `resultsToSkip` | Zero-based offset for pagination |

## Response notes

The official documentation describes search results as a list of jobs with an
ID, employer name, title, description, location, and optional salary bounds.
The CLI accepts the common JSON field names (`jobId`, `employerName`,
`jobTitle`, `jobDescription`, `locationName`, and salary fields), including
case variants. It also accepts optional `datePosted` and `jobUrl` fields when
present. The documented search schema does not promise either field, so the CLI
normalizes missing values to `null` for `date` and derives a Reed URL from the
title and ID when necessary.

The details endpoint returns the job description, salary and currency/type,
employment type, expiry date, external application URL when applicable, and a
URL to the Reed listing. Field names are normalized from camelCase, PascalCase,
or legacy `IdJob` / `NameEmployer` variants.
