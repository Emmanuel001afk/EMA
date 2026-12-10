package com.ema.assistant

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * Offline country facts: bundled open tables, honest local misses for known
 * countries with missing fields, and null for unknown subjects so requests
 * fall through to other layers. Nothing here invents a value.
 */
class EmaCountryFactsTest {
    private val today = LocalDate.of(2026, 10, 18)
    private fun a(q: String) = EmaKnowledge.answer(q, today)?.text

    @Test fun capitalOfKnownCountry() {
        assertEquals("The capital of Ghana is Accra.", a("What is the capital of Ghana?"))
        assertEquals("The capital of Ghana is Accra.", a("capital of Ghana"))
        assertEquals("The capital of Ghana is Accra.", a("Ghana's capital"))
        assertEquals("The capital of France is Paris.", a("The capital of France"))
        val southAfrica = a("What is the capital of South Africa?")!!
        assertTrue(southAfrica.contains("Pretoria, Cape Town and Bloemfontein"))
        assertEquals("The capital of United States is Washington, D.C.", a("What is the capital of the USA?"))
        assertEquals("fact", EmaKnowledge.answer("What is the capital of Ghana?", today)?.kind)
    }

    @Test fun populationFormatsMillionsAndExactSmallCounts() {
        val nigeria = a("What is the population of Nigeria?")!!
        assertTrue(nigeria.contains("about 244.3 million"))
        val ghana = a("How many people live in Ghana?")!!
        assertTrue(ghana.contains("about 35.3 million"))
        assertTrue(ghana.endsWith("(from EMA's bundled country data)."))
        val possessive = a("What is Ghana's population?")!!
        assertTrue(possessive.contains("about 35.3 million"))
        val bouvet = a("What is the population of Bouvet Island?")!!
        assertTrue(bouvet.contains("Bouvet Island has no permanent population"))
    }

    @Test fun currencyForwardAndReverseLookups() {
        assertEquals("Japan uses the Japanese Yen (JPY).", a("What currency does Japan use?"))
        assertEquals("Nigeria uses the Nigerian Naira (NGN).", a("What is the currency of Nigeria?"))
        assertEquals("Nigeria uses the Nigerian Naira (NGN).", a("What country uses the naira?"))
        val dollar = a("What country uses the dollar?")!!
        assertTrue(dollar.contains("Several countries"))
        assertNull(a("What country uses the most oil?"))
    }

    @Test fun locationContinentAndCapitalReverse() {
        assertEquals("Ghana is in Africa (Western Africa).", a("Where is Ghana?"))
        assertEquals("Ghana is in Africa (Western Africa).", a("What is the continent of Ghana?"))
        assertEquals("Accra is in Ghana.", a("Where is Accra?"))
        assertEquals("Taiwan is in Asia (Eastern Asia).", a("Where is Taiwan?"))
        val drc = a("Where is the DRC?")!!
        assertTrue(drc.startsWith("The Democratic Republic of Congo is in Africa"))
        assertEquals("Accra is the capital of Ghana.", a("What country is Accra in?"))
    }

    @Test fun languagesIsoDialingAndArea() {
        val languages = a("What languages does Ghana speak?")!!
        assertTrue(languages.contains("Akan, Ewe, Ga-adangme, Gurma, Joruba and Mossi"))
        val official = a("What are the official languages of Ghana?")!!
        assertTrue(official.contains("Mossi"))
        assertEquals(
            "The ISO codes for Ghana are GH (alpha-2), GHA (alpha-3) and 288 (numeric).",
            a("What is the ISO code of Ghana?")
        )
        assertEquals("The dialing code for Ghana is +233.", a("What is the dialing code of Ghana?"))
        val area = a("What is the area of Ghana?")!!
        assertTrue(area.contains("238,533 km"))
        val big = a("How big is Ghana?")!!
        assertTrue(big.contains("92,098 sq mi"))
    }

    @Test fun aggregatesAndCounts() {
        assertEquals(
            "My offline data lists 59 countries and territories in Africa.",
            a("How many countries are in Africa?")
        )
        assertEquals(
            "My offline data lists 253 countries and territories.",
            a("How many countries are there?")
        )
        val largest = a("What is the largest country?")!!
        assertTrue(largest.startsWith("The largest country in my offline data is Russia"))
        val smallest = a("What is the smallest country?")!!
        assertTrue(smallest.contains("Holy See (Vatican City State), at 0.4 km"))
        val populous = a("What is the most populous country?")!!
        assertTrue(populous.contains("India, at about 1.4 billion people"))
    }

    @Test fun independenceDatesAndNationalDishes() {
        assertEquals("Ghana gained independence on 6 March 1957.", a("When did Ghana gain independence?"))
        assertEquals(
            "United States gained independence on 4 July 1776.",
            a("When did the United States gain independence?")
        )
        assertEquals(
            "Albania gained independence on 28 November 1912.",
            a("What is the independence date of Albania?")
        )
        assertEquals("France became independent in 843.", a("When did France gain independence?"))
        assertEquals("The national dish of Nigeria is Jollof rice.", a("What is the national dish of Nigeria?"))
        val usDish = a("What is the national dish of the United States?")!!
        assertTrue(usDish.contains("Hamburger, Hot dog, Fried chicken, Buffalo wings and Apple pie"))
        val indiaDish = a("What is the national dish of India?")!!
        assertTrue(indiaDish.contains("no officially announced national dish"))
    }

    @Test fun unknownSubjectFallsThroughToNull() {
        assertNull(a("What is the capital of Narnia?"))
        assertNull(a("What is the currency of Narnia?"))
        assertNull(a("Is Narnia a country?"))
        assertNull(a("How many countries are in Narnia?"))
        assertNull(a("Where is my car?"))
    }

    @Test fun knownCountryMissingFieldIsHonestLocalMiss() {
        val iso = a("What is the ISO code of England?")!!
        assertTrue(iso.contains("I don't have ISO codes for England"))
        val palestine = a("What is the currency of Palestine?")!!
        assertTrue(palestine.contains("I don't have a currency for Palestine"))
        val montCurrency = a("What is the currency of Montenegro?")!!
        assertTrue(montCurrency.contains("I don't have a currency for Montenegro"))
        val montDial = a("What is the dialing code of Montenegro?")!!
        assertTrue(montDial.contains("I don't have a dialing code for Montenegro"))
        val englandInd = a("What is the independence date of England?")!!
        assertTrue(englandInd.contains("I don't have an independence date for England"))
        val scotlandArea = a("What is the area of Scotland?")!!
        assertTrue(scotlandArea.contains("I don't have an area for Scotland"))
        val antarctica = a("What is the capital of Antarctica?")!!
        assertTrue(antarctica.contains("I don't have a capital for Antarctica"))
        val russiaDish = a("What is the national dish of Russia?")!!
        assertTrue(russiaDish.contains("I don't have a national dish for Russia"))
    }

    @Test fun spokenAliasesResolveToCanonicalRows() {
        assertEquals("The capital of Myanmar is Rangoon and Nay Pyi Taw.", a("What is the capital of Burma?"))
        assertEquals("The capital of Timor-Leste is Dili.", a("What is the capital of East Timor?"))
        assertEquals("The capital of Eswatini is Mbabane and Lobamba.", a("What is the capital of Swaziland?"))
        val uk = a("What is the capital of the UK?")!!
        assertTrue(uk.contains("London"))
        val usa = a("Is USA a country?")!!
        assertTrue(usa.contains("United States is a country in North America"))
        assertEquals("Yes, Ghana is a country in Africa.", a("Is Ghana a country?"))
    }

    @Test fun pluralPossessivesAndStatements() {
        assertEquals("The capital of United States is Washington, D.C.", a("What is the United States' capital?"))
        val usPopulation = a("What is the United States' population?")!!
        assertTrue(usPopulation.contains("about 338.0 million"))
        assertEquals("The capital of France is Paris.", a("The capital of France"))
        assertEquals("The capital of Japan is Tokyo.", a("capital of japan"))
    }

    @Test fun calculationAndReasoningStillWinTheChain() {
        assertEquals("15% of 2,400 is 360.", a("What is 15% of 2400?"))
        assertEquals(0.0, EmaKnowledge.answer("population standard deviation of 2, 2", today)!!.value!!, 0.0)
        assertNull(a("set a timer for 5 minutes"))
        assertNull(a("open youtube"))
        assertNull(a("tell me about cats and dogs"))
        assertNull(a("volume to 50 percent"))
        assertNull(a("call 911"))
        assertNull(a("play songs from 2010 to 2020"))
    }

    @Test fun decideIsLocalForFactsInEveryMode() {
        for (mode in EmaAssistantMode.values()) {
            val decision = EmaQuestionPolicy.decide("What is the capital of Ghana?", mode, false)
            assertTrue("$mode", decision is EmaQuestionPolicy.Decision.Local)
            assertTrue((decision as EmaQuestionPolicy.Decision.Local).answer.contains("Accra"))
        }
        assertEquals(
            EmaQuestionPolicy.Decision.Unavailable,
            EmaQuestionPolicy.decide("How do I cook rice?", EmaAssistantMode.NATIVE_ONLY, true)
        )
    }
}
