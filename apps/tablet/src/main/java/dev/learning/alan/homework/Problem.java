package dev.learning.alan.homework;

import java.io.IOException;

/** Only explicit, locally written errors from the file handlers may reach the UI. */
final class Problem extends IOException {
    private static final long serialVersionUID = 1L;
    Problem(String text) { super(text); }
}
