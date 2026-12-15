"""Tests for domain normalisation and matching."""

from __future__ import annotations

import pytest

from src.core.domains import (
    domain_matches,
    normalize_domain,
    registrable_domain,
    unwrap_redirect,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://www.GEP.com/solutions/", "gep.com"),
        ("www.gep.com", "gep.com"),
        ("gep.com", "gep.com"),
        ("HTTP://Blog.Gep.Com", "blog.gep.com"),
        ("https://gep.com.", "gep.com"),
        ("", ""),
        ("   ", ""),
        ("https://", ""),
    ],
)
def test_normalize_domain(raw, expected):
    assert normalize_domain(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://blog.gep.com/x", "gep.com"),
        ("news.bbc.co.uk", "bbc.co.uk"),
        ("shop.example.com.au", "example.com.au"),
        ("gep.com", "gep.com"),
        ("localhost", "localhost"),
        ("93.184.216.34", "93.184.216.34"),
        ("a.b.c.d.example.org", "example.org"),
    ],
)
def test_registrable_domain(raw, expected):
    assert registrable_domain(raw) == expected


def test_domain_matches_subdomains_but_not_lookalikes():
    assert domain_matches("https://blog.gep.com/post", "gep.com")
    assert domain_matches("www.gep.com", "https://gep.com")
    assert not domain_matches("notgep.com", "gep.com")
    assert not domain_matches("gep.com.evil.example", "gep.com")


def test_domain_matches_handles_blanks():
    assert not domain_matches("", "gep.com")
    assert not domain_matches("gep.com", "")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Found live: a Manulife Canada run attributed these to the suffix.
        ("https://www.cmhc-schl.gc.ca/en/professionals", "cmhc-schl.gc.ca"),
        ("https://www.manulife.com.vn/vi/ca-nhan.html", "manulife.com.vn"),
        ("https://www.ontario.ca/page/x", "ontario.ca"),
        ("https://sub.service.gov.hk/a", "service.gov.hk"),
    ],
)
def test_multi_label_suffixes_keep_three_labels(raw, expected):
    assert registrable_domain(raw) == expected


class TestUnwrapRedirect:
    def test_reads_the_destination_out_of_a_google_url_wrapper(self):
        wrapped = (
            "https://www.google.com/url?sa=i&source=web&rct=j"
            "&url=https%3A%2F%2Fwww.ratehub.ca%2Finsurance&psig=AOvVaw0"
        )
        assert unwrap_redirect(wrapped) == "https://www.ratehub.ca/insurance"
        assert registrable_domain(unwrap_redirect(wrapped)) == "ratehub.ca"

    def test_leaves_the_opaque_goto_wrapper_alone(self):
        # The `url=` payload here is an encoded blob, not a URL; it has to stay
        # flagged for the resolver rather than be guessed at.
        opaque = "https://www.google.com/goto?url=CAESYwHEIkXXRHP0vWXRMPnC4z9x"
        assert unwrap_redirect(opaque) == opaque

    def test_leaves_an_ordinary_url_alone(self):
        plain = "https://www.manulife.ca/personal/insurance.html"
        assert unwrap_redirect(plain) == plain

    def test_ignores_a_non_google_host_that_merely_mentions_google(self):
        other = "https://example.com/post?url=https://google.com/x"
        assert unwrap_redirect(other) == other

    def test_takes_q_when_url_is_absent(self):
        assert unwrap_redirect("https://google.com/url?q=https://sunlife.ca/a") == (
            "https://sunlife.ca/a"
        )
