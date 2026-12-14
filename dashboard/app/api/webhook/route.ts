import { NextResponse } from 'next/server';
import { supabase } from '@/lib/supabase';

function getControlKeyboard(isPaused: boolean) {
  return {
    inline_keyboard: [
      [
        isPaused
          ? { text: '▶️ تشغيل (Resume)', callback_data: 'resume_scraper' }
          : { text: '⏸️ إيقاف مؤقت (Pause)', callback_data: 'pause_scraper' }
      ],
      [
        { text: '🚀 تشغيل دورة الآن', callback_data: 'run_now' }
      ]
    ]
  };
}

export async function POST(request: Request) {
  const TELEGRAM_BOT_TOKEN = process.env.TELEGRAM_BOT_TOKEN;
  const GITHUB_PAT = process.env.GITHUB_PAT;
  const repoOwner = 'aisikaa24-svg';
  const repoName = 'Scythe-Cloud';
  const workflowId = 'scrape.yml';

  if (!TELEGRAM_BOT_TOKEN || !GITHUB_PAT) {
    return NextResponse.json({ error: 'Config missing' }, { status: 500 });
  }

  try {
    const body = await request.json();

    // Handle Interactive Button Clicks (Callback Query)
    if (body.callback_query) {
      const cb = body.callback_query;
      const chatId = cb.message?.chat?.id;
      const messageId = cb.message?.message_id;
      const data = cb.data;

      // Always answer callback query to stop loading spinner
      await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/answerCallbackQuery`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ callback_query_id: cb.id })
      });

      if (!chatId || !messageId) return NextResponse.json({ ok: true });

      if (data === 'pause_scraper' || data === 'resume_scraper') {
        const isPaused = data === 'pause_scraper';
        await supabase.from("system_settings").upsert({ key: "scraper_paused", value: isPaused ? "true" : "false" });

        await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/editMessageText`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            chat_id: chatId,
            message_id: messageId,
            text: isPaused
              ? '⏸️ **حالة السيرفر: متوقف مؤقتاً**\nلن يتم سحب أو إرسال أي ملفات حتى تقوم بتشغيله.'
              : '🟢 **حالة السيرفر: يعمل**\nسيستمر السحب والإرسال تلقائياً حسب الجدول.',
            parse_mode: 'Markdown',
            reply_markup: getControlKeyboard(isPaused)
          })
        });
        return NextResponse.json({ ok: true });
      }

      if (data === 'run_now') {
        const { data: lockData } = await supabase.from("system_settings").select("value").eq("key", "scraper_locked").single();
        if (lockData?.value === "true") {
          await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              chat_id: chatId,
              text: '⚠️ هناك دورة قيد التشغيل حالياً، يرجى الانتظار حتى تنتهي.'
            })
          });
          return NextResponse.json({ ok: true });
        }

        await supabase.from("system_settings").upsert({ key: "scraper_locked", value: "true" });
        const telegramRes = await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            chat_id: chatId,
            text: '🚀 SCYTHE: تم بدء دورة سحب فورية!'
          })
        });
        const sentMsg = await telegramRes.json();
        const telegramMsgId = sentMsg.result?.message_id;

        await fetch(`https://api.github.com/repos/${repoOwner}/${repoName}/actions/workflows/${workflowId}/dispatches`, {
          method: 'POST',
          headers: {
            'Accept': 'application/vnd.github.v3+json',
            'Authorization': `Bearer ${GITHUB_PAT}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            ref: 'main',
            inputs: { telegram_msg_id: telegramMsgId ? String(telegramMsgId) : '' }
          })
        });
        return NextResponse.json({ ok: true });
      }

      return NextResponse.json({ ok: true });
    }

    const message = body.message?.text;
    const chatId = body.message?.chat?.id;

    if (!message || !chatId) {
      return NextResponse.json({ ok: true }); // Acknowledge message silently
    }

    const lowerMsg = message.toLowerCase();

    // 1. Handle Unlock Command
    if (lowerMsg === '/unlock') {
      await supabase.from("system_settings").upsert({ key: "scraper_locked", value: "false" });
      await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ chat_id: chatId, text: '🔓 SCYTHE: Mission Lock Reset. System Ready.' })
      });
      return NextResponse.json({ ok: true });
    }

    if (lowerMsg === '/run' || lowerMsg === '/extract') {
      // Check for Active Mission Lock
      const { data: lockData } = await supabase.from("system_settings").select("value").eq("key", "scraper_locked").single();
      
      if (lockData?.value === "true") {
        await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ 
            chat_id: chatId, 
            text: '⚠️ MISSION BLOCKED: An extraction is already in progress. Please wait for completion.' 
          })
        });
        return NextResponse.json({ ok: true });
      }

      // Set Lock
      await supabase.from("system_settings").upsert({ key: "scraper_locked", value: "true" });

      // 1. Reply to user: Mission Start (and capture its ID)
      const telegramRes = await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          chat_id: chatId,
          text: '🚀 SCYTHE: Extraction Mission Initialized! Stand by for vectors...'
        })
      });
      const sentMsg = await telegramRes.json();
      const telegramMsgId = sentMsg.result?.message_id;

      // 2. Trigger GitHub Action with the Message ID as input
      const response = await fetch(`https://api.github.com/repos/${repoOwner}/${repoName}/actions/workflows/${workflowId}/dispatches`, {
        method: 'POST',
        headers: {
          'Accept': 'application/vnd.github.v3+json',
          'Authorization': `Bearer ${GITHUB_PAT}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ 
          ref: 'main',
          inputs: {
            telegram_msg_id: telegramMsgId ? String(telegramMsgId) : ''
          }
        })
      });

      if (!response.ok) {
        // Inform user if trigger failed
        await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            chat_id: chatId,
            text: '❌ ERROR: Failed to trigger mission. Is GITHUB_PAT set correctly?'
          })
        });
      }
    } else {
        // Show Interactive Control Panel for any other message (/start, /menu, etc.)
        const { data: pauseData } = await supabase.from("system_settings").select("value").eq("key", "scraper_paused").single();
        const isPaused = pauseData?.value === "true";

        await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              chat_id: chatId,
              text: isPaused
                ? '⏸️ **لوحة تحكم SCYTHE**\nالحالة الحالية: **متوقف مؤقتاً**'
                : '🟢 **لوحة تحكم SCYTHE**\nالحالة الحالية: **يعمل**',
              parse_mode: 'Markdown',
              reply_markup: getControlKeyboard(isPaused)
            })
          });
    }

    return NextResponse.json({ ok: true });
  } catch (err: any) {
    console.error('Webhook error:', err);
    return NextResponse.json({ error: err.message }, { status: 500 });
  }
}
