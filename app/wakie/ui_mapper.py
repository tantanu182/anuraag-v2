"""Wakie UI selector map.

The single source of truth for the Android resource IDs the bot depends on.
These IDs are carried **verbatim from V1** (``wakie/ui_mapper.py`` there), where
they were proven against the real app. Isolating them here means a future Wakie
app update that renames an ID is a one-file change.

App-owned IDs are derived from the configured package so that changing the
package (:class:`~app.core.config.DeviceConfig`) keeps the selectors in sync.
Framework IDs (``android:id/...``) are fixed literals.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class UiSelectors:
    """Fully-qualified resource IDs and xpaths for the Wakie chat UI.

    Build via :meth:`for_package` rather than constructing directly, so every
    app-owned id gets the correct ``<package>:id/`` prefix.
    """

    package: str

    # --- app-owned resource-id suffixes (prefixed with "<package>:id/") ------
    bubble: str = ""            # chat row container
    username: str = ""          # com.wakie.android:id/name
    quote_name: str = ""        # reply-thread quoted author
    message_text: str = ""      # message body
    message_time: str = ""      # relative time label ("now", "1m", ...)
    chat_input: str = ""        # text_input
    list_container: str = ""    # listContainer
    input_container: str = ""   # input_container
    send_button: str = ""       # primary send button id
    fab_mic: str = ""           # mic FAB
    tab_title: str = ""         # CHAT tab title

    # --- framework / fixed literals -----------------------------------------
    chat_list: str = "android:id/list"

    # --- send-button fallback ids (order matters), carried from V1 -----------
    send_button_fallbacks: tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def for_package(cls, package: str) -> "UiSelectors":
        """Construct the selector map for ``package`` (default Wakie IDs)."""

        def rid(suffix: str) -> str:
            return f"{package}:id/{suffix}"

        return cls(
            package=package,
            bubble=rid("bubble"),
            username=rid("name"),
            quote_name=rid("quote_name"),
            message_text=rid("text"),
            message_time=rid("message_time"),
            chat_input=rid("text_input"),
            list_container=rid("listContainer"),
            input_container=rid("input_container"),
            send_button=rid("send"),
            fab_mic=rid("fab_mic"),
            tab_title=rid("tab_title"),
            send_button_fallbacks=(
                rid("send"),
                rid("btn_send"),
                rid("send_button"),
                rid("action_send"),
                rid("ib_send"),
                rid("iv_send"),
                rid("image_send"),
            ),
        )

    # --- xpath helpers (used by the reader/sender in later milestones) -------

    def by_id(self, resource_id: str) -> str:
        """XPath matching an exact resource id."""
        return f'//*[@resource-id="{resource_id}"]'

    @property
    def bubble_xpath(self) -> str:
        """XPath selecting every visible chat bubble row."""
        return self.by_id(self.bubble)
