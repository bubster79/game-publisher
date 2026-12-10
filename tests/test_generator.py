"""Run basic tests locally using pytest after installing the required packages.."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pymupdf
from build_game_site import build_site

def test_host_only_build(tmp_path):
    game=tmp_path/'games'/'Sample Game'; (game/'pdfs').mkdir(parents=True); (game/'surveys').mkdir()
    for stem in ('010_Intro','020_Feedback'):
        with pymupdf.open() as doc:
            page=doc.new_page();page.insert_text((72,72),'Test station');doc.save(game/'pdfs'/f'{stem}.pdf')
    (game/'surveys'/'010_Intro.txt').write_text('suggestion=What is your goal?')
    (game/'surveys'/'020_Feedback.txt').write_text('question=How was it?')
    site=tmp_path/'site'; assert build_site(tmp_path/'games',site,100,api_url='/api/game')==2
    manifest=json.loads((site/'manifest.json').read_text())['sample-game']
    assert not manifest['010-intro']['survey']['options']
    assert len(manifest['020-feedback']['survey']['options'])==4
    assert (site/'host'/'sample-game'/'monitor.html').exists()
    assert (site/'sample-game'/'index.html').exists()
    assert (site/'sample-game'/'010-intro.html').exists()
    for page in site.rglob('*.html'):
        assert 'no-cors' not in page.read_text()
    monitor=(site/'host'/'sample-game'/'monitor.html').read_text()
    assert 'Archive team' in monitor and "action:'archiveTeam'" in monitor
    published=tmp_path/'published-games.txt';published.write_text('')
    assert build_site(tmp_path/'games',site,100,published,'/api/game')==0
    assert json.loads((site/'manifest.json').read_text())=={}
