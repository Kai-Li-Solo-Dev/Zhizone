## Summary

- What changed and why:

## Zhiyi & Architecture Checklist

- [ ] 3-Zone boundaries intact (`System -> Supply -> Core`, `System -> Core`; zero I/O in Core; zero `zhizone.system` imports in Supply; System files `<= 150` lines with zero `ast` imports)
- [ ] Modified Core/Supply units obey `CC <= 6`, `nesting <= 3`, `<= 25` non-empty lines/fn and passed `zhiyi build`
- [ ] `python3 -m unittest tests/test_zhizone_e2e.py -v` passes
- [ ] Relative Markdown links verified (`python3 .github/scripts/check_md_links.py`)
- [ ] `structure_map.md` / `README.md` updated if CLI contract or boundaries changed
