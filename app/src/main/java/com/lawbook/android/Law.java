package com.lawbook.android;

/** 一部法律法规的元信息（列表用，不含全文） */
public class Law {
    public long id;
    public String title = "";
    public String level = "";
    public String category = "";
    public String office = "";        // 发布机关
    public String docNumber = "";     // 发文文号
    public String publish = "";       // 公布日期
    public String effective = "";     // 施行日期
    public String abolishDate = "";   // 废止日期（有则展示）
    public String status = "";        // 现行有效 / 已废止 / 尚未施行 / 部分修改
    public String note = "";          // 效力备注（废止依据等）
    public String content = "";
    public boolean hasContent = true;  // false=标题占位，正文待更新
    public String sourceUrl = "";       // 官网原文链接（占位条目跳转用）
}
