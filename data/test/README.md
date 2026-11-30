# Hidden files

Checked only at milestones, with `python3 bench.py --sandbox --test`. Never tune on them.
This folder is left out of the agents' copy of the project. [`../README.md`](../README.md) explains how the files were split.

| File | What it is | Source | License | Changes | zopfli: smaller, time |
|---|---|---|---|---|---|
| `image/kodim08.ppm` | Photo: half-timbered houses | [Kodak test images](https://r0k.us/graphics/kodak/) | Released by Kodak for unrestricted use (see note) | PNG decoded to raw RGB (PPM) | 8.53%, 7.14x |
| `image/kodim20.ppm` | Photo: a small plane | [Kodak test images](https://r0k.us/graphics/kodak/) | Released by Kodak for unrestricted use (see note) | PNG decoded to raw RGB (PPM) | 9.28%, 6.89x |
| `pdf/fed-shed-2023.pdf` | Federal Reserve Board, Economic Well-Being of U.S. Households in 2023 | [federalreserve.gov](https://www.federalreserve.gov/publications/files/2023-report-economic-well-being-us-households-202405.pdf) | Public domain (US government work) | None | 0.29%, 9.60x |
| `pdf/us-constitution.pdf` | The Constitution of the United States, House Document 110-50 | [govinfo.gov](https://www.govinfo.gov/content/pkg/CDOC-110hdoc50/pdf/CDOC-110hdoc50.pdf) | Public domain (US government work) | None | 0.90%, 11.91x |
| `text/owid-co2.csv` | CO2 and greenhouse gas emissions by country and year | [Our World in Data](https://github.com/owid/co2-data) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Cut to 4 MiB | 9.48%, 11.58x |
| `text/war-and-peace.txt` | War and Peace, Leo Tolstoy (English) | [Project Gutenberg #2600](https://www.gutenberg.org/ebooks/2600) | Public domain in the US; [Project Gutenberg License](https://www.gutenberg.org/policy/license.html) included in the file | None | 4.86%, 12.82x |

**Note on the Kodak images:** they are the standard test set in image compression research. The page that hosts them states its
understanding that Kodak released them for unrestricted usage. There is no formal license text.
