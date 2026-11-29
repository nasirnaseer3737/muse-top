import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse_top.config import Config
from muse_top.memory import Memory
from muse_top.social import (
    PLATFORMS,
    build_post,
    derive_hashtags,
    draft_post,
    list_posts,
    normalise_platform,
    parse_hashtags,
    save_post_draft,
)
from muse_top.tools import build_default_registry


class TestPlatforms(unittest.TestCase):
    def test_limits_match_nz_social_scheduler(self):
        self.assertEqual(PLATFORMS["linkedin"]["limit"], 3000)
        self.assertEqual(PLATFORMS["x"]["limit"], 280)
        self.assertEqual(PLATFORMS["facebook"]["limit"], 2000)

    def test_hashtag_caps(self):
        self.assertEqual(PLATFORMS["linkedin"]["max_hashtags"], 5)
        self.assertEqual(PLATFORMS["x"]["max_hashtags"], 2)
        self.assertEqual(PLATFORMS["facebook"]["max_hashtags"], 3)

    def test_normalise_platform_aliases(self):
        self.assertEqual(normalise_platform("twitter"), "x")
        self.assertEqual(normalise_platform("Tweet"), "x")
        self.assertEqual(normalise_platform("LinkedIn"), "linkedin")
        self.assertEqual(normalise_platform("FACEBOOK"), "facebook")
        self.assertIsNone(normalise_platform("instagram"))
        self.assertIsNone(normalise_platform(""))


class TestParseHashtags(unittest.TestCase):
    def test_string_with_hashes(self):
        self.assertEqual(
            parse_hashtags("#WordPress, SEO, #AI"),
            ["#WordPress", "#SEO", "#AI"],
        )

    def test_semicolons_and_dupes(self):
        self.assertEqual(
            parse_hashtags("WordPress; wordpress; #SEO"),
            ["#WordPress", "#SEO"],
        )

    def test_list_input(self):
        self.assertEqual(parse_hashtags(["AI", "#SEO"]), ["#AI", "#SEO"])

    def test_invalid_tags_dropped(self):
        self.assertEqual(parse_hashtags("hello world, good-one"), [])
        self.assertEqual(parse_hashtags(None), [])
        self.assertEqual(parse_hashtags(123), [])

    def test_derive_from_topic(self):
        tags = derive_hashtags("WordPress security tips for small business", 5)
        self.assertIn("#WordPress", tags)
        self.assertIn("#Security", tags)
        self.assertNotIn("#For", tags)  # stopword
        self.assertLessEqual(len(tags), 5)

    def test_derive_caps(self):
        tags = derive_hashtags("one two three four five six seven", 2)
        self.assertEqual(len(tags), 2)

    def test_derive_keeps_two_letter_acronyms(self):
        tags = derive_hashtags("AI automation for small business", 5)
        self.assertIn("#AI", tags)


class TestBuildPost(unittest.TestCase):
    def test_linkedin_post(self):
        post = build_post("AI automation for small business", "linkedin")
        self.assertEqual(post["platform"], "linkedin")
        self.assertIn("AI automation for small business", post["text"])
        self.assertLessEqual(post["chars"], 3000)
        self.assertEqual(post["chars"], len(post["text"]))
        self.assertLessEqual(len(post["hashtags"]), 5)
        self.assertIn("?", post["text"])  # ends with a question/takeaway

    def test_x_post_within_280(self):
        post = build_post("AI automation for small business", "x")
        self.assertEqual(post["platform"], "x")
        self.assertLessEqual(post["chars"], 280)
        self.assertLessEqual(len(post["hashtags"]), 2)

    def test_x_long_topic_truncated_not_over_limit(self):
        long_topic = " ".join(["word"] * 60)
        post = build_post(long_topic, "x")
        self.assertLessEqual(post["chars"], 280)
        self.assertTrue(post["text"].endswith("…") or post["chars"] <= 280)

    def test_facebook_post(self):
        post = build_post("local SEO for dentists", "facebook")
        self.assertEqual(post["platform"], "facebook")
        self.assertLessEqual(post["chars"], 2000)
        self.assertLessEqual(len(post["hashtags"]), 3)

    def test_twitter_alias_builds_x_post(self):
        post = build_post("WordPress security", "twitter")
        self.assertEqual(post["platform"], "x")
        self.assertLessEqual(post["chars"], 280)

    def test_unknown_platform_raises(self):
        with self.assertRaises(ValueError) as ctx:
            build_post("topic", "instagram")
        self.assertIn("Unknown platform", str(ctx.exception))

    def test_empty_topic_raises(self):
        with self.assertRaises(ValueError):
            build_post("   ", "linkedin")

    def test_link_included(self):
        post = build_post(
            "WordPress security", "linkedin",
            link="https://digimits.site/wordpress-security/",
        )
        self.assertIn("https://digimits.site/wordpress-security/", post["text"])
        self.assertEqual(post["link"], "https://digimits.site/wordpress-security/")
        self.assertLessEqual(post["chars"], 3000)

    def test_link_included_on_x_within_limit(self):
        post = build_post(
            "WordPress security", "x",
            link="https://digimits.site/wordpress-security/",
        )
        self.assertIn("digimits.site", post["text"])
        self.assertLessEqual(post["chars"], 280)

    def test_supplied_hashtags_capped(self):
        post = build_post(
            "WordPress security", "x",
            hashtags="#A, #B, #C, #D",
        )
        self.assertEqual(len(post["hashtags"]), 2)
        for tag in post["hashtags"]:
            self.assertIn(tag, post["text"])

    def test_tones_change_hook(self):
        texts = {
            tone: build_post("WordPress security", "linkedin", tone=tone)["text"]
            for tone in ("professional", "friendly", "bold", "educational", "funny")
        }
        self.assertEqual(len(set(texts.values())), 5)

    def test_invalid_tone_falls_back_to_professional(self):
        post = build_post("WordPress security", "linkedin", tone="weird")
        self.assertEqual(post["tone"], "professional")

    def test_deterministic(self):
        first = build_post("AI automation", "linkedin", tone="bold")
        second = build_post("AI automation", "linkedin", tone="bold")
        self.assertEqual(first["text"], second["text"])

    def test_note_labels_template_not_ai(self):
        post = build_post("AI automation", "linkedin")
        self.assertIn("not AI-written", post["note"])


class TestSaveAndListPosts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.posts = Path(self.tmp.name) / "posts"

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_round_trip(self):
        post = build_post("WordPress security", "linkedin")
        result = save_post_draft(self.posts, post)
        self.assertIn("Post draft saved", result)
        self.assertIn("Not posted", result)
        files = sorted(self.posts.glob("post-draft-*.json"))
        self.assertEqual(len(files), 1)
        data = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "draft")
        self.assertEqual(data["platform"], "linkedin")
        self.assertEqual(data["text"], post["text"])
        self.assertIn("not posted", data["note"])

    def test_list_newest_first(self):
        first = build_post("topic one", "x")
        second = build_post("topic two", "facebook")
        save_post_draft(self.posts, first)
        save_post_draft(self.posts, second)
        listing = list_posts(self.posts)
        self.assertIn("2 post draft(s)", listing)
        self.assertIn("topic two", listing)
        self.assertLess(
            listing.index("topic two"), listing.index("topic one")
        )

    def test_list_empty_dir(self):
        self.assertIn("No post drafts", list_posts(self.posts))

    def test_list_skips_corrupt_files(self):
        self.posts.mkdir(parents=True)
        (self.posts / "post-draft-bad-001.json").write_text(
            "{not json", encoding="utf-8"
        )
        save_post_draft(self.posts, build_post("good topic", "x"))
        self.assertIn("1 post draft(s)", list_posts(self.posts))

    def test_no_posting_code_in_module(self):
        source = Path(__file__).resolve().parents[1].joinpath(
            "muse_top", "social.py"
        ).read_text(encoding="utf-8")
        for banned in ("urllib", "requests", "api.twitter", "graph.facebook",
                       "tweepy", "http.client"):
            self.assertNotIn(banned, source)


class TestDraftPost(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.posts = Path(self.tmp.name) / "posts"

    def tearDown(self):
        self.tmp.cleanup()

    def test_draft_saves_and_returns_text(self):
        result = draft_post(
            "AI automation for small business", "linkedin",
            posts_dir=self.posts,
        )
        self.assertIn("Linkedin post draft", result)
        self.assertIn("AI automation for small business", result)
        self.assertIn("Not posted", result)
        self.assertEqual(len(list(self.posts.glob("post-draft-*.json"))), 1)

    def test_draft_unknown_platform_returns_error_no_file(self):
        result = draft_post("topic", "instagram", posts_dir=self.posts)
        self.assertIn("Error", result)
        self.assertIn("Unknown platform", result)
        self.assertEqual(list(self.posts.glob("post-draft-*.json")), [])

    def test_draft_empty_topic_returns_error(self):
        result = draft_post("", "x", posts_dir=self.posts)
        self.assertIn("Error", result)
        self.assertEqual(list(self.posts.glob("post-draft-*.json")), [])


class TestSocialToolRegistry(unittest.TestCase):
    def test_tools_registered_and_callable(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            config = Config(posts_dir=base / "posts")
            registry = build_default_registry(Memory(base / "memory.json"), config)
            self.assertIn("draft_post", registry.names())
            self.assertIn("list_posts", registry.names())
            result = registry.call(
                "draft_post",
                {"topic": "WordPress security", "platform": "x"},
            )
            self.assertIn("X post draft", result)
            self.assertTrue((base / "posts").exists())
            listed = registry.call("list_posts")
            self.assertIn("1 post draft(s)", listed)
            self.assertIn("WordPress security", listed)

    def test_config_posts_dir_env(self):
        import os

        os.environ["MUSE_TOP_POSTS_DIR"] = "/tmp/muse-top-test-posts"
        try:
            config = Config.from_env()
            self.assertEqual(str(config.posts_dir), "/tmp/muse-top-test-posts")
        finally:
            del os.environ["MUSE_TOP_POSTS_DIR"]


if __name__ == "__main__":
    unittest.main()
