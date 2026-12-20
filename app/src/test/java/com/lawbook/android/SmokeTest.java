package com.lawbook.android;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import android.app.Application;
import android.view.LayoutInflater;
import android.view.View;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.List;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = App.class)
public class SmokeTest {

    @Test
    public void databaseAndSearchWork() {
        Application app = RuntimeEnvironment.getApplication();
        LawDb db = LawDb.get(app);
        db.open();
        assertEquals(10774, db.total());
        assertEquals("2026-12-13", db.meta("data_version", ""));

        int n = db.count("违约金", "法律");
        assertTrue("法律中的违约金应能检索到", n > 0);

        List<Law> rows = db.page("违约金", "法律", 0, 20);
        assertTrue(rows.size() > 0);
        Law l = db.byId(rows.get(0).id);
        assertNotNull(l);
        assertTrue(l.content.length() > 100);

        List<Law> local = db.page("", "地方性法规", 0, 20);
        assertTrue("地方性法规应存在", local.size() > 0);
    }

    @Test
    public void markdownPaginationWorks() {
        Application app = RuntimeEnvironment.getApplication();
        LawDb db = LawDb.get(app);
        db.open();
        Law l = db.page("", "法律", 0, 1).get(0);
        l = db.byId(l.id);
        MarkdownUtil.Doc doc = MarkdownUtil.parse(l.content);
        assertTrue(doc.blocks.size() > 0);
        assertTrue(doc.paginate(900).size() >= 1);
        CharSequence s = MarkdownUtil.render(doc.paginate(900).get(0), 17);
        assertTrue(s.length() > 0);
    }

    @Test
    public void layoutsInflate() {
        Application app = RuntimeEnvironment.getApplication();
        app.setTheme(R.style.AppTheme);
        LayoutInflater inflater = LayoutInflater.from(app);
        View a = inflater.inflate(R.layout.activity_main, null);
        View b = inflater.inflate(R.layout.activity_reader, null);
        View c = inflater.inflate(R.layout.activity_settings, null);
        View d = inflater.inflate(R.layout.item_law, null);
        assertNotNull(a);
        assertNotNull(b);
        assertNotNull(c);
        assertNotNull(d);
    }
}
