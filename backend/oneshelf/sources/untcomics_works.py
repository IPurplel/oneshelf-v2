"""The UNT Government Comics offered: U.S. federal government publications, checked on 2026-12-24 against the
collection's OAI-PMH records and first pages (rules and left-out records: docs/source-ledger/untcomics.md).
Generated from those records; ``key`` is the record's ARK name."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Work:
    key: str
    title: str
    publisher: str
    year: str


WORKS: tuple[Work, ...] = (
    Work(
        "metadc2015666",
        "A Harvest of Hope",
        "U.S. Department of Health, Education, and Welfare. Social Security Administration",
        "1962",
    ),
    Work(
        "metadc2015669",
        "A Student Guide to Title IX",
        "U.S. Department of Health, Education, and Welfare. Education Division. Office of Education",
        "1977",
    ),
    Work(
        "metadc2015670",
        "A Time of Change",
        "U.S. Department of Health and Human Services. Public Health Service",
        "1988",
    ),
    Work("metadc2015672", "ADMATCH Adventures", "U.S. Bureau of the Census", "1974"),
    Work("metadc2015682", "Bail-Out and Ejection Sense", "U.S. Navy", "1958"),
    Work(
        "metadc2015683",
        "Bill Davis Gets a Social Security Card",
        "U.S. Department of Health, Education, and Welfare. Social Security Administration",
        "1963",
    ),
    Work("metadc2015684", "Bomb Threats", "U.S. Department of Defense. Department of the Army", "1975"),
    Work(
        "metadc2015685",
        "Bullets? or Words?: A Brief Presentation of the Mission, Aims, and Techniques of Psychological Warfare",
        "U.S. Department of the Air Force",
        "1951",
    ),
    Work(
        "metadc2015689",
        "Carlos' Tragic and Mysterious Illness: How Carlos Almost Died by Eating Contaminated Raw Oysters",
        "U.S. Food and Drug Administration",
        "2003",
    ),
    Work(
        "metadc2015690",
        "Personal Affairs: Check Writing and Dishonored Check Lesson Plan",
        "U.S. Department of the Army. Headquarters",
        "1977",
    ),
    Work(
        "metadc2015694",
        "Common Sense About Taking Disciplinary Action",
        "U.S. Veterans Administration",
        "1957",
    ),
    Work(
        "metadc2015695",
        "Let Me Tell You How Dad Got Sick!",
        "U.S. Department of Agriculture. Food Safety and Inspection Service",
        "2017",
    ),
    Work("metadc2015697", "Contraception", "U.S. Army", "1980"),
    Work("metadc2015700", "Discipline Sense", "U.S. Navy", "1951"),
    Work(
        "metadc2015701",
        "Discovering Yourself in the Brain Age: Journey to the Universe of Inner Space",
        "U.S. Department of Health, Education, and Welfare. Public Health Service. National Institutes of Health",
        "1973",
    ),
    Work("metadc2015702", "Ditching Sense", "U.S. Navy", "1958"),
    Work(
        "metadc2015703",
        "Don't Be Fuelish: Tips for the Motorist: 30 Good Ways to Make Gas Go Further",
        "U.S. Federal Energy Administration. Office of Energy Conservation and Environment",
        "1975",
    ),
    Work(
        "metadc2015708",
        "Education Sense: Prepared for the Armed Forces",
        "U.S. Bureau of Naval Personnel",
        "1950",
    ),
    Work(
        "metadc2015717",
        "Financial Crossroads: Financial Counseling, Debt Prevention, Credit Buying",
        "U.S. Department of the Army. Headquarters",
        "1975",
    ),
    Work(
        "metadc2015718",
        "Food Stamps for You",
        "U.S. Department of Agriculture. Food and Nutrition Service",
        "1971",
    ),
    Work("metadc2015719", "Getting Acquainted", "U.S. Bureau of Land Management", "1990"),
    Work(
        "metadc2015721",
        "Good News for Household Workers: Your Earnings Now Can Bring Monthly Social Security Checks Later on for You and Your Family--and You Can Look Forward to Having Hospital Insurance When You Retire",
        "U.S. Department of Health, Education, and Welfare. Social Security Administration",
        "1967",
    ),
    Work(
        "metadc2015725",
        "Hooked!",
        "National Institute of Mental Health. Public Health Service. U.S. Department of Health, Education, and Welfare",
        "1967",
    ),
    Work(
        "metadc2015727",
        "If Your Baby Must Travel in Wartime",
        "U.S. Department of Labor. Children's Bureau",
        "1944",
    ),
    Work(
        "metadc2015729",
        "...In Other Peoples' Homes",
        "U.S. Department of Health, Education, and Welfare. Social Security Administration",
        "1963",
    ),
    Work("metadc2015730", "It's Your Move!", "U.S. Navy Department. Naval Supply Systems Command", "1972"),
    Work(
        "metadc2015734",
        "Joe Wheeler Finds a Job and Learns About Social Security",
        "U.S. Department of Health, Education, and Welfare. Social Security Administration",
        "1964",
    ),
    Work("metadc2015735", "John's First Job", "U.S. Department of Health, Education, and Welfare", "1956"),
    Work("metadc2015748", "Military Courtesy", "U.S. Army", "1952"),
    Work("metadc2015754", "Night Flying Sense", "U.S. Navy", "1955"),
    Work(
        "metadc2015757",
        "The M561/M792 Gama Goat: Operation and Preventive Maintenance",
        "U.S. Department of the Army",
        "1979",
    ),
    Work(
        "metadc2015759",
        "Organizational Maintenance Guide for Leaders",
        "U.S. Department of the Army. Headquarters",
        "1983",
    ),
    Work("metadc2015763", "Playing It Safe in the Water", "U.S. Department of the Army", "1980"),
    Work(
        "metadc2015766",
        "Position Classification Exposed!",
        "U.S. Veterans Administration. Office of Personnel",
        "1958",
    ),
    Work(
        "metadc2015767",
        "Preventive Maintenance of Lead-Acid Batteries: The 'Lectric Factory",
        "U.S. Department of the Army",
        "1978",
    ),
    Work("metadc2015768", "Public Relations Sense", "U.S. Navy. Bureau of Naval Personnel", "1951"),
    Work(
        "metadc2015772",
        "Security Sense",
        "U.S. Navy. Office of the Chief of Naval Operations. Aviation Training Division",
        "1964",
    ),
    Work(
        "metadc2015774",
        "Shark Sense",
        "U.S. Navy. Office of the Chief of Naval Operations. Aviation Training Division",
        "1959",
    ),
    Work("metadc2015776", "Smokey's Record", "U.S. Department of Agriculture. Forest Service", "1968"),
    Work("metadc2015781", "Sprocket Man", "U.S. Consumer Product Safety Commission", "1978"),
    Work(
        "metadc2015784",
        "Strong for the People",
        "U.S. Armed Forces Information and Education Division. Office of the Secretary of Defense",
        "1951",
    ),
    Work(
        "metadc2015789",
        "Swept and Delta Wing Sense",
        "U.S. Navy. Office of the Chief of Naval Operations. Aviation Training Division",
        "1955",
    ),
    Work(
        "metadc2015793",
        "The Army Standardized Combat PLL and Combat ASL Program",
        "U.S. Department of the Army",
        "1985",
    ),
    Work("metadc2015798", "The Docs: A Graphic Novel", "U.S. The Naval Health Research Center", "2010"),
    Work(
        "metadc2015799",
        "The Fastest Gun in the West, Vulcan",
        "U.S. Department of the Army. Army Combat Arms Training Board",
        "1976",
    ),
    Work(
        "metadc2015800",
        "The Future Is Now!",
        "U.S. Department of Health, Education, and Welfare. Social Security Administration",
        "1969",
    ),
    Work(
        "metadc2015946",
        "The Artificial Kidney: What It Is, How It Works",
        "U.S. Department of Health, Education, and Welfare. Public Health Service",
        "1967",
    ),
    Work(
        "metadc2015947",
        "Three Who Came Back!",
        "U.S. Department of Health, Education, and Welfare. Social Security Administration",
        "1965",
    ),
    Work("metadc2015948", "Time of Decision", "U.S. Department of the Army", "1950"),
    Work(
        "metadc2015951",
        "Uniformed Services Savings Program",
        "U.S. Department of the Army. Headquarters",
        "1969",
    ),
    Work(
        "metadc2015952",
        "Troubleshooting Equipment in Combat Units",
        "U.S. Department of the Army. Headquarters",
        "1973",
    ),
    Work("metadc2015956", "Weekend Warrior Sense", "U.S. Navy", "1956"),
    Work("metadc2015957", "Who Needs It?: VD", "U.S. Department of the Army. Headquarters", "1984"),
    Work(
        "metadc2015959",
        "Without a Trace: The Wilderness Challenge",
        "U.S. Department of Agriculture. Forest Service. Pacific Northwest Region",
        "1984",
    ),
    Work(
        "metadc2015961",
        "Your Consumer Affairs Handbook: A Checklist",
        "U.S. Department of the Army. Headquarters",
        "1975",
    ),
    Work("metadc2015962", "Basic Training: Your First Step", "U.S. Department of the Army", "1968"),
    Work("metadc2016498", "Classification in a Nutshell (1958)", "U.S. Civil Service Commission", "1958"),
    Work("metadc2016499", "Classification in a Nutshell (1961)", "U.S. Civil Service Commission", "1961"),
    Work(
        "metadc2424052",
        "DIME Comix & Stories: Using the Census Bureau's GBF/DIME System",
        "U.S. Bureau of the Census",
        "1975",
    ),
)
