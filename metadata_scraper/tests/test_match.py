from pathlib import Path

import pytest

from bjj_pipeline.organizer.errors import MatchError
from bjj_pipeline.organizer.match import detect_media_mode, flatten_chapters, match_season, match_volumes, parse_videos
from bjj_pipeline.organizer.models import Chapter, Volume
from bjj_pipeline.organizer.naming import parse_video


def _vols(n: int, chapters_each: int = 1) -> list[Volume]:
    volumes = []
    for i in range(1, n + 1):
        chapters = tuple(Chapter(f"V{i}C{c}", (c - 1) * 1000) for c in range(1, chapters_each + 1))
        volumes.append(Volume(name=f"Volume {i}", chapters=chapters))
    return volumes


def test_equal_count_pairs_by_order():
    files = [Path(f"TitleVol{i}.mp4") for i in (1, 2, 3, 4)]
    pairs, extras, _ = match_volumes(files, _vols(4))
    assert [p[0].volume_number for p in pairs] == [1, 2, 3, 4]
    assert extras == []


def test_new_preferred_over_duplicate():
    files = [Path("GordonRyanVol1.mp4"), Path("GordonRyanVol1NEW.mp4")]
    pairs, extras, warnings = match_volumes(files, _vols(1))
    assert pairs[0][0].path.name == "GordonRyanVol1NEW.mp4"
    assert extras[0].name == "GordonRyanVol1.mp4"
    assert warnings


def test_product_title_volume_uses_trailing_disc():
    files = [Path(f"OpenGuardVolume2byJohnDanaher{i}.mp4") for i in range(1, 9)]
    for index, path in enumerate(files, start=1):
        parsed = parse_video(path)
        assert parsed.volume_number == index
        assert parsed.part_number is None
        assert parsed.local_title is None
        assert not parsed.is_segmented_name
    pairs, extras, warnings = match_volumes(files, _vols(8, chapters_each=3))
    assert [pair[0].volume_number for pair in pairs] == list(range(1, 9))
    assert [pair[0].path.name for pair in pairs] == [path.name for path in files]
    assert extras == []
    assert warnings == []


def test_executive_summary_disc_counts_as_a_volume():
    files = [
        Path("HalfButterflyMasterybyBrianGlick1NEW.mp4.mp4"),
        Path("HalfButterflyMasterybyBrianGlick2.mp4.mp4"),
        Path("HalfButterflyMasterybyBrianGlick3.mp4.mp4"),
        Path("HalfButterflyMasterybyBrianGlick4EXECUTIVESUMMARY.mp4.mp4"),
    ]
    result = match_season(files, _vols(4, chapters_each=3))
    assert result.mode == "volume"
    assert result.extras == []
    assert [item.parsed.path.name for item in result.items[::3]] == [path.name for path in files]


def test_dvd_bonus_discs_follow_main_volumes():
    files = [
        Path("Keenan Cornelius   The Worm Guard DVD 1 [ZofVvwJcx4k].webm"),
        Path("Keenan Cornelius   The Worm Guard DVD 2 [5F2YZ4hN2Y0].webm"),
        Path("Keenan Cornelius  - The Worm Guard DVD Bonus 1 [aCzfpDzlTiU].webm"),
        Path("Keenan Cornelius   The Worm Guard DVD Bonus 2 [lk9nfD8vCPk].webm"),
    ]
    result = match_season(files, _vols(4, chapters_each=2))
    assert result.mode == "volume"
    assert result.extras == []
    assert [item.parsed.volume_number for item in result.items[::2]] == [1, 2, 3, 4]
    assert [item.parsed.path.name for item in result.items[::2]] == [path.name for path in files]
    assert "DVD Bonus" in " ".join(result.warnings)


def test_too_few_files_aborts():
    files = [Path("TitleVol1.mp4"), Path("TitleVol2.mp4")]
    with pytest.raises(MatchError, match="Fewer local videos"):
        match_volumes(files, _vols(4))


def test_leftover_becomes_extra():
    files = [Path(f"TitleVol{i}.mp4") for i in range(1, 6)]
    pairs, extras, warnings = match_volumes(files, _vols(4))
    assert len(pairs) == 4
    assert extras[0].name == "TitleVol5.mp4"
    assert warnings


def test_unparsed_equal_count_pairs_by_name():
    files = [Path("aaa.mp4"), Path("bbb.mp4")]
    pairs, extras, warnings = match_volumes(files, _vols(2))
    assert [p[0].path.name for p in pairs] == ["aaa.mp4", "bbb.mp4"]
    assert extras == []
    assert any("sorted name" in w for w in warnings)


def test_flatten_chapters():
    volumes = _vols(2, chapters_each=3)
    flat = flatten_chapters(volumes)
    assert [(v, c) for v, c, _, _ in flat] == [(1, 1), (1, 2), (1, 3), (2, 1), (2, 2), (2, 3)]


def test_mode_segmented_when_fanatics_names():
    files = [
        Path("4533018132578-01-01- Introduction.mp4"),
        Path("4533018132578-01-02- Next.mp4"),
        Path("4533018132578-02-01- Other.mp4"),
    ]
    parsed = parse_videos(files)
    volumes = _vols(2, chapters_each=2)
    volumes[1] = Volume("Volume 2", (Chapter("Other", 0),))
    assert detect_media_mode(parsed, volumes) == "segmented"


def test_mode_volume_when_file_count_matches_volumes():
    files = [Path(f"TitleVol{i}.mp4") for i in (1, 2, 3, 4)]
    parsed = parse_videos(files)
    assert detect_media_mode(parsed, _vols(4, chapters_each=5)) == "volume"


def test_mode_segmented_when_file_count_equals_chapters():
    files = [Path(f"clip{i:02d}.mp4") for i in range(1, 7)]
    parsed = parse_videos(files)
    assert detect_media_mode(parsed, _vols(2, chapters_each=3)) == "segmented"


def test_mode_one_chapter_per_volume_is_segmented():
    files = [Path(f"TitleVol{i}.mp4") for i in (1, 2, 3, 4)]
    parsed = parse_videos(files)
    assert detect_media_mode(parsed, _vols(4, chapters_each=1)) == "segmented"


def test_match_season_segmented_preserves_vol_ch_order():
    files = [
        Path("4533018132578-02-01- World One.mp4"),
        Path("4533018132578-01-02- Collar.mp4"),
        Path("4533018132578-01-01- Introduction.mp4"),
    ]
    volumes = [
        Volume("Volume 1", (Chapter("Introduction", 0), Chapter("Collar And Sleeve", 1000))),
        Volume("Volume 2", (Chapter("World One Outside Control", 0),)),
    ]
    result = match_season(files, volumes)
    assert result.mode == "segmented"
    assert [(i.volume_number, i.chapter_number) for i in result.items] == [(1, 1), (1, 2), (2, 1)]
    assert result.items[0].chapter_title == "Introduction"
    assert result.items[1].chapter_title == "Collar And Sleeve"
    assert result.items[2].chapter_title == "World One Outside Control"
    assert result.items[0].parsed.path.name.endswith("Introduction.mp4")


def test_bundle_disc_numbers_align_to_product_volumes():
    files = [
        Path("6617708494946-09-01- Dlr Overview.mp4"),
        Path("6617708494946-09-02- Gi Vs No Gi.mp4"),
        Path("6617708494946-10-01- Waiter Overview.mp4"),
    ]
    volumes = [
        Volume("Volume 1", (Chapter("DLR overview", 0), Chapter("Gi vs no gi", 0))),
        Volume("Volume 2", (Chapter("Waiter overview", 0),)),
    ]
    result = match_season(files, volumes)
    assert result.mode == "segmented"
    assert [(item.volume_number, item.chapter_number) for item in result.items] == [
        (1, 1),
        (1, 2),
        (2, 1),
    ]
    assert result.items[0].parsed.path.name.startswith("6617708494946-09-01")
    assert result.items[2].parsed.path.name.startswith("6617708494946-10-01")
    assert any("bundle sequence" in warning for warning in result.warnings)


def test_bundle_shift_when_disc_number_collides_with_later_volume():
    files = [
        Path("6644438007906-02-01- Side.mp4"),
        Path("6644438007906-02-02- Underhook.mp4"),
        Path("6644438007906-03-01- Shoulder.mp4"),
    ]
    volumes = [
        Volume("Volume 1", (Chapter("Side", 0), Chapter("Underhook", 0))),
        Volume("Volume 2", (Chapter("Shoulder", 0),)),
    ]
    result = match_season(files, volumes)
    assert [(item.volume_number, item.chapter_number) for item in result.items] == [
        (1, 1),
        (1, 2),
        (2, 1),
    ]
    assert result.items[0].parsed.path.name.endswith("Side.mp4")
    assert any("bundle sequence" in warning for warning in result.warnings)


def test_near_complete_segment_match_skips_missing_chapter():
    files = [Path(f"6644438007906-02-{index:02d}- Chapter {index}.mp4") for index in range(1, 10)]
    volumes = [Volume("Volume 1", tuple(Chapter(f"Chapter {index}", 0) for index in range(1, 11)))]
    result = match_season(files, volumes)
    assert [item.chapter_number for item in result.items] == list(range(1, 10))
    assert any("1.10 Chapter 10" in warning for warning in result.warnings)


def test_in_range_segment_numbers_are_not_shifted():
    files = [Path("6617708494946-01-01- Introduction.mp4")]
    result = match_season(files, [Volume("Volume 1", (Chapter("Introduction", 0),))])
    assert result.items[0].volume_number == 1
    assert result.items[0].chapter_number == 1
    assert not any("bundle sequence" in warning for warning in result.warnings)


def test_match_season_volume_expands_chapters():
    files = [Path("TitleVol1.mp4"), Path("TitleVol2.mp4")]
    volumes = _vols(2, chapters_each=3)
    result = match_season(files, volumes)
    assert result.mode == "volume"
    assert len(result.items) == 6
    assert [(i.volume_number, i.chapter_number) for i in result.items] == [
        (1, 1),
        (1, 2),
        (1, 3),
        (2, 1),
        (2, 2),
        (2, 3),
    ]
    assert result.items[0].split_start_ms == 0
    assert result.items[0].split_end_ms == 1000
    assert result.items[2].split_end_ms is None
    assert result.items[0].parsed.path == result.items[1].parsed.path


def test_untimed_chapter_list_keeps_one_file_per_volume():
    files = [Path(f"OpenGuardSeatedVolume{i}.mp4") for i in range(1, 3)]
    volumes = [
        Volume("Volume 1", (Chapter("Intro", 0), Chapter("Goal setting", 0))),
        Volume("Volume 2", (Chapter("Ankle pick", 0), Chapter("De ashi", 0))),
    ]
    result = match_season(files, volumes)
    assert result.mode == "volume"
    assert len(result.items) == 2
    assert [item.chapter_title for item in result.items] == ["Volume 1", "Volume 2"]
    assert [item.split_start_ms for item in result.items] == [None, None]
    assert [chapter.title for chapter in result.items[0].toc] == ["Intro", "Goal setting"]
    assert any("without timestamps" in warning for warning in result.warnings)


def test_match_season_skip_chapters_keeps_volumes_whole():
    files = [Path("TitleVol1.mp4"), Path("TitleVol2.mp4")]
    result = match_season(files, _vols(2, chapters_each=4), skip_chapters=True)
    assert result.mode == "volume"
    assert len(result.items) == 2
    assert [i.chapter_number for i in result.items] == [1, 1]
    assert result.items[0].split_start_ms is None


def test_match_season_too_few_segments_aborts():
    files = [Path("4533018132578-01-01- Introduction.mp4")]
    with pytest.raises(MatchError, match="Fewer local videos than scraped chapters"):
        match_season(files, _vols(1, chapters_each=3))


def test_parse_video_imported_for_sanity():
    assert parse_video(Path("TitleVol1.mp4")).volume_number == 1


def _fanatics_clip(volume: int, chapter: int, title: str) -> Path:
    return Path(f"6558079811682-{volume:02d}-{chapter:02d}- {title}.mp4")


def test_segment_match_follows_titles_when_course_order_differs():
    """Download numbers and the course table disagree for this product.

    Volume 2 inserts Standing Front Head before Elbow Pass Double.
    Volumes 4 and 5 are swapped, and volume 5 inserts Turtle Intro first.
    Index pairing then warns that Elbow Pass Double is Standing Front Head.
    """
    files = [
        _fanatics_clip(1, index, f"Lesson {index}")
        for index in range(1, 64)
    ]
    files.append(_fanatics_clip(3, 1, "Bridge"))
    files.extend(
        _fanatics_clip(2, index, title)
        for index, title in enumerate(
            (
                "Top Entries Down Block",
                "Knee Cut",
                "Torreando",
                "Broadening Our Definitions",
                "Elbow Pass Double",
                "Kosoto Go Behind",
            ),
            start=1,
        )
    )
    wrestling = (
        "Wrestling Vs Jiu Jitsu",
        "Negating The Half Guard Pull",
        "The Wrestlers Mindset",
        "Preventing Four Point Position",
        "Killing Wrestlers",
        "Exploring Mobility",
        "Maki Komi Peterson Roll",
        "Knee Block Go Behind",
        "Knee Block Go Behind To High Wrist",
        "Knee Block Go Behind To Crucifix Back Take",
        "Arm Drag Go Behind",
        "Arm Trap Go Behind",
        "Mis Directional Go Behind",
    )
    anaconda = (
        "Cross Jump",
        "Anaconda",
        "Anaconda 2",
        "Anaconda Back Take",
        "Peruvian Neck Tie",
        "Darce",
    )
    files.extend(_fanatics_clip(4, index, title) for index, title in enumerate(wrestling, start=1))
    files.extend(_fanatics_clip(5, index, title) for index, title in enumerate(anaconda, start=1))
    volumes = [
        Volume("Volume 1", tuple(Chapter(f"Lesson {index}", 0) for index in range(1, 64))),
        Volume(
            "Volume 2",
            (
                Chapter("Top Entries / Down Block", 0),
                Chapter("Knee Cut", 189000),
                Chapter("Torreando", 340000),
                Chapter("Broadening Our Definitions", 529000),
                Chapter("Standing Front Head / Intro", 1285000),
                Chapter("Elbow Pass Double", 1591000),
                Chapter("Kosoto Go Behind", 1753000),
            ),
        ),
        Volume("Volume 3", (Chapter("Bridge", 0),)),
        Volume("Volume 4", tuple(Chapter(title, 0) for title in anaconda)),
        Volume(
            "Volume 5",
            tuple(
                Chapter(title, 0)
                for title in (
                    "Turtle Intro To Front Head",
                    "Wrestling vs Jiu Jitsu",
                    "Negating the Half Guard Pull",
                    "The Wrestlers Mindset",
                    "Preventing Four Point Position",
                    "Killing Wrestlers",
                    "Exploring Mobility",
                    "Maki Komi/ Peterson Roll",
                    "Knee Block Go Behind",
                    "Knee Block Go Behind to High Wrist",
                    "Knee Block Go Behind to Crucifix Back Take",
                    "Arm Drag Go Behind",
                    "Arm Trap Go Behind",
                    "Mis Directional Go Behind",
                )
            ),
        ),
    ]
    result = match_season(files, volumes)
    paired = {
        item.parsed.path.name: (item.volume_number, item.chapter_number, item.chapter_title)
        for item in result.items
    }
    assert paired[_fanatics_clip(2, 5, "Elbow Pass Double").name] == (2, 6, "Elbow Pass Double")
    assert paired[_fanatics_clip(2, 6, "Kosoto Go Behind").name] == (2, 7, "Kosoto Go Behind")
    assert paired[_fanatics_clip(5, 1, "Cross Jump").name] == (4, 1, "Cross Jump")
    assert paired[_fanatics_clip(4, 1, "Wrestling Vs Jiu Jitsu").name] == (
        5,
        2,
        "Wrestling vs Jiu Jitsu",
    )
    assert paired[_fanatics_clip(4, 7, "Maki Komi Peterson Roll").name][0:2] == (5, 8)
    assert not any(warning.startswith("Title mismatch") for warning in result.warnings)
    assert any("Standing Front Head / Intro" in warning for warning in result.warnings)
    assert any("Turtle Intro To Front Head" in warning for warning in result.warnings)
    assert result.extras == []


def test_title_match_does_not_steal_an_agreed_index_pair():
    files = [
        Path("6558079811682-01-01- Knee Cut.mp4"),
        Path("6558079811682-01-02- Knee Cut.mp4"),
    ]
    volumes = [
        Volume("Volume 1", (Chapter("Downblock", 0), Chapter("Knee Cut", 1000))),
    ]
    result = match_season(files, volumes)
    by_chapter = {item.chapter_number: item.parsed.path.name for item in result.items}
    assert by_chapter[1].endswith("01-01- Knee Cut.mp4")
    assert by_chapter[2].endswith("01-02- Knee Cut.mp4")

