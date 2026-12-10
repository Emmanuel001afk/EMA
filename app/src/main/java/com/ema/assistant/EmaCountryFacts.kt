package com.ema.assistant

import java.text.Normalizer
import java.util.Locale

/**
 * Offline country facts from the bundled open datasets (see EmaCountryFactsData
 * for sources and field layout). Answers only what the table contains: an
 * unknown subject returns null so the request falls through to other layers,
 * while a known country with a missing field gets an honest local miss.
 * Nothing here invents a value.
 */
object EmaCountryFacts {

    private class Country(
        val name: String,
        val iso2: String,
        val iso3: String,
        val isoNumeric: String,
        val capitals: List<String>,
        val population: Long, // -1 when the table has no figure
        val currencyCode: String,
        val currencyName: String,
        val continent: String,
        val region: String,
        val languages: List<String>,
        val areaKm2: Double, // -1 when missing
        val dial: String,
        val independence: String,
        val dish: String
    )

    private val countries: List<Country> by lazy { EmaCountryFactsData.ROWS.map(::parseRow) }

    private val byName: Map<String, Country> by lazy {
        val map = LinkedHashMap<String, Country>()
        for (country in countries) map.putIfAbsent(normalize(country.name), country)
        map
    }

    /** Capital text (full segment or a comma-separated part) -> country. */
    private val byCapital: Map<String, Pair<Country, String>> by lazy {
        val map = LinkedHashMap<String, Pair<Country, String>>()
        for (country in countries) {
            for (segment in country.capitals) {
                map.putIfAbsent(normalize(segment), country to segment)
                for (part in segment.split(",")) {
                    val key = normalize(part)
                    if (key.length >= 3) map.putIfAbsent(key, country to part.trim())
                }
            }
        }
        map
    }

    /**
     * Spoken short forms -> the canonical country name. Keys are already in
     * [normalize] form; values are display names resolved through [byName].
     */
    private val ALIASES: Map<String, String> = mapOf(
        "usa" to "United States", "u s" to "United States", "u s a" to "United States",
        "united states of america" to "United States",
        "uk" to "United Kingdom", "britain" to "United Kingdom", "great britain" to "United Kingdom",
        "uae" to "United Arab Emirates",
        "burma" to "Myanmar", "swaziland" to "Eswatini", "macedonia" to "North Macedonia",
        "czechia" to "Czech Republic",
        "ivory coast" to "Ivory Coast", "cote divoire" to "Ivory Coast", "cote d ivoire" to "Ivory Coast",
        "drc" to "The Democratic Republic of Congo", "dr congo" to "The Democratic Republic of Congo",
        "democratic republic of the congo" to "The Democratic Republic of Congo",
        "fiji" to "Fiji Islands",
        "vatican" to "Holy See (Vatican City State)", "vatican city" to "Holy See (Vatican City State)",
        "east timor" to "Timor-Leste",
        "turkiye" to "Turkey", "holland" to "Netherlands",
        "russian federation" to "Russia", "viet nam" to "Vietnam",
        "republic of ireland" to "Ireland",
        "antigua" to "Antigua and Barbuda",
        "st kitts" to "Saint Kitts and Nevis", "st kitts and nevis" to "Saint Kitts and Nevis",
        "st lucia" to "Saint Lucia",
        "st vincent" to "Saint Vincent and the Grenadines",
        "st vincent and the grenadines" to "Saint Vincent and the Grenadines",
        "bosnia" to "Bosnia and Herzegovina",
        "trinidad" to "Trinidad and Tobago",
        "sao tome" to "Sao Tome and Principe"
    )

    private val CONTINENT_ALIASES: Map<String, String> = mapOf("australia" to "oceania")
    private val WORLD_SUBJECTS: Set<String> = setOf("world", "earth", "globe", "planet")

    private class Rule(val pattern: Regex, val handler: (MatchResult) -> String?)

    // Order matters only where phrasings overlap; aggregates precede the
    // reverse-capital "what country is X in" rule.
    private val RULES: List<Rule> = listOf(
        Rule(Regex("^(?:what(?:'s| is) the )?(largest|smallest|most populous|most populated|biggest) country(?: in the world)?$")) { m ->
            aggregate(m.groupValues[1])
        },
        Rule(Regex("^(?:which|what) country is the (largest|smallest|most populous|most populated|biggest)(?: in the world)?$")) { m ->
            aggregate(m.groupValues[1])
        },
        Rule(Regex("^(?:what|which) country is (.+) in$")) { m -> reverseCapital(m.groupValues[1]) },
        Rule(Regex("^(?:what|which) country(?:'s)? capital is (.+)$")) { m -> reverseCapital(m.groupValues[1]) },
        Rule(Regex("^(?:what|which) country(?:'s)? (?:uses|use) (?:the )?(.+)$")) { m -> reverseCurrency(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the |the )?capital(?: city)? of (.+)$")) { m -> capital(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) (?:the )?)?(.+?)'s? capital(?: city)?$")) { m -> capital(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the |the )?population of (.+)$")) { m -> population(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) (?:the )?)?(.+?)'s? population$")) { m -> population(m.groupValues[1]) },
        Rule(Regex("^how many people live in (.+)$")) { m -> population(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the |the )?(?:currency(?: code)? of|money of) (.+)$")) { m -> currency(m.groupValues[1]) },
        Rule(Regex("^(?:what currency does (.+) use)$")) { m -> currency(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) (?:the )?)?(.+?)'s? currency$")) { m -> currency(m.groupValues[1]) },
        Rule(Regex("^(?:where is|where's) (.+?)(?: located)?$")) { m -> location(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the |the )?continent of (.+)$")) { m -> location(m.groupValues[1]) },
        Rule(Regex("^what(?:'s| is| are)?(?: the)? (?:official )?languages? (?:of|spoken in) (.+)$")) { m -> languages(m.groupValues[1]) },
        Rule(Regex("^what languages? (?:are )?(?:spoken )?(?:in|of) (.+)$")) { m -> languages(m.groupValues[1]) },
        Rule(Regex("^(?:what languages? does (.+) speak)$")) { m -> languages(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the )?iso(?: code)? (?:of|for) (.+)$")) { m -> isoCodes(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the )?(?:alpha[- ]?[23]|numeric) code (?:of|for) (.+)$")) { m -> isoCodes(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the )?abbreviation (?:code )?(?:of|for) (.+)$")) { m -> isoCodes(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) the )?(?:dialing|dial|calling|phone|telephone|country) (?:code|prefix) (?:of|for) (.+)$")) { m -> dialing(m.groupValues[1]) },
        Rule(Regex("^(?:how (?:big|large) is) (.+)$")) { m -> area(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is)|tell me) the (?:area|size|land area) of (.+)$")) { m -> area(m.groupValues[1]) },
        Rule(Regex("^(?:area|size) of (.+)$")) { m -> area(m.groupValues[1]) },
        Rule(Regex("^how many countries (?:are )?(?:in|on) (.+)$")) { m -> count(m.groupValues[1]) },
        Rule(Regex("^how many countries are there in (.+)$")) { m -> count(m.groupValues[1]) },
        Rule(Regex("^how many countries (?:are there|exist)(?: in the world)?$")) { _ -> total() },
        Rule(Regex("^(?:when did (.+) (?:gain|declare|get|win) independence)$")) { m -> independence(m.groupValues[1]) },
        Rule(Regex("^(?:when was (.+) independent)$")) { m -> independence(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) (?:the )?independence (?:date|year|day) of (.+))$")) { m -> independence(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) (?:the )?national dish(?:es)? of (.+))$")) { m -> dish(m.groupValues[1]) },
        Rule(Regex("^(?:what(?:'s| is) (?:the )?)?(.+?)'s? national dish(?:es)?$")) { m -> dish(m.groupValues[1]) },
        Rule(Regex("^is (.+) a country$")) { m -> isCountry(m.groupValues[1]) }
    )

    /** Entry point: [raw] may be any case or trailing punctuation. */
    fun answer(raw: String): String? {
        var q = raw.trim().replace('’', '\'')
        q = q.trimEnd('?', '.', '!').trim().lowercase(Locale.ROOT)
        q = q.replace(Regex("\\s+"), " ")
        if (q.isEmpty() || q.length > 200) return null
        for (rule in RULES) {
            rule.pattern.matchEntire(q)?.let { m ->
                runCatching { rule.handler(m) }.getOrNull()?.let { return it }
            }
        }
        return null
    }

    // ------------------------------------------------------------- handlers

    private fun capital(subject: String): String? {
        val country = lookup(subject) ?: return null
        if (country.capitals.isEmpty()) return miss("a capital", country.name)
        val capText = joinNatural(country.capitals)
        return "The capital of ${country.name} is $capText${if (capText.endsWith(".")) "" else "."}"
    }

    private fun population(subject: String): String? {
        val country = lookup(subject) ?: return null
        val pop = country.population
        if (pop < 0) return miss("a population", country.name)
        if (pop == 0L) return "${country.name} has no permanent population (from EMA's bundled country data)."
        return "The population of ${country.name} is ${formatPopulation(pop)} (from EMA's bundled country data)."
    }

    private fun currency(subject: String): String? {
        val country = lookup(subject) ?: return null
        return formatCurrency(country)
    }

    private fun location(subject: String): String? {
        lookup(subject)?.let { return formatLocation(it) }
        val key = normalize(subject)
        byCapital[key]?.let { (country, display) -> return "$display is in ${country.name}." }
        return null
    }

    private fun languages(subject: String): String? {
        val country = lookup(subject) ?: return null
        if (country.languages.isEmpty()) return miss("language data", country.name)
        val shown = if (country.languages.size <= 6) {
            joinNatural(country.languages)
        } else {
            "${joinNatural(country.languages.take(5))} and ${country.languages.size - 5} more"
        }
        return "Languages spoken in ${country.name} include $shown."
    }

    private fun isoCodes(subject: String): String? {
        val country = lookup(subject) ?: return null
        val parts = buildList {
            if (country.iso2.isNotEmpty()) add("${country.iso2} (alpha-2)")
            if (country.iso3.isNotEmpty()) add("${country.iso3} (alpha-3)")
            if (country.isoNumeric.isNotEmpty()) add("${country.isoNumeric} (numeric)")
        }
        if (parts.isEmpty()) return miss("ISO codes", country.name)
        return "The ISO codes for ${country.name} are ${joinNatural(parts)}."
    }

    private fun dialing(subject: String): String? {
        val country = lookup(subject) ?: return null
        if (country.dial.isEmpty()) return miss("a dialing code", country.name)
        return "The dialing code for ${country.name} is +${country.dial}."
    }

    private fun area(subject: String): String? {
        val country = lookup(subject) ?: return null
        if (country.areaKm2 < 0) return miss("an area", country.name)
        return "${country.name} covers ${formatSquareKm(country.areaKm2)} km² (about ${formatSquareMiles(country.areaKm2)} sq mi)."
    }

    private fun count(subject: String): String? {
        val key = normalize(subject)
        if (key in WORLD_SUBJECTS) return total()
        val wanted = CONTINENT_ALIASES[key] ?: key
        val match = countries.firstOrNull { normalize(it.continent) == wanted } ?: return null
        val n = countries.count { normalize(it.continent) == normalize(match.continent) }
        return "My offline data lists $n countries and territories in ${match.continent}."
    }

    private fun total(): String = "My offline data lists ${countries.size} countries and territories."

    private fun aggregate(kind: String): String? = when (kind) {
        "largest", "biggest" -> {
            val country = countries.filter { it.areaKm2 > 0 }.maxByOrNull { it.areaKm2 } ?: return null
            "The largest country in my offline data is ${country.name}, at ${formatSquareKm(country.areaKm2)} km²."
        }
        "smallest" -> {
            val country = countries.filter { it.areaKm2 > 0 }.minByOrNull { it.areaKm2 } ?: return null
            "The smallest country in my offline data is ${country.name}, at ${formatSquareKm(country.areaKm2)} km²."
        }
        else -> {
            val country = countries.filter { it.population > 0 }.maxByOrNull { it.population } ?: return null
            "The most populous country in my offline data is ${country.name}, at ${formatPopulation(country.population)} people."
        }
    }

    private fun independence(subject: String): String? {
        val country = lookup(subject) ?: return null
        val value = country.independence
        if (value.isEmpty()) return miss("an independence date", country.name)
        return if (Regex("\\d{3,4}").matches(value)) {
            "${country.name} became independent in $value."
        } else {
            "${country.name} gained independence on $value."
        }
    }

    private fun dish(subject: String): String? {
        val country = lookup(subject) ?: return null
        val dish = country.dish
        if (dish.isEmpty()) return miss("a national dish", country.name)
        if (dish.startsWith("no officially", ignoreCase = true)) {
            return "${country.name} has no officially announced national dish."
        }
        if (dish.contains(", ")) {
            val parts = dish.split(",").map { it.trim() }.filter { it.isNotBlank() }
            val listed = if (parts.size > 6) parts.take(5) else parts
            val tail = if (parts.size > 6) "and ${parts.size - 5} more" else null
            val body = tail?.let { "${joinNatural(listed)} $it" } ?: joinNatural(listed)
            return "The national dishes of ${country.name} include $body."
        }
        return "The national dish of ${country.name} is $dish."
    }

    private fun isCountry(subject: String): String? {
        val country = lookup(subject) ?: return null
        return if (country.continent.isNotEmpty()) {
            "Yes, ${country.name} is a country in ${country.continent}."
        } else {
            "Yes, ${country.name} is in my offline country data."
        }
    }

    private fun reverseCapital(subject: String): String? {
        val key = normalize(subject)
        byCapital[key]?.let { (country, display) ->
            return "$display is the capital of ${country.name}."
        }
        lookup(subject)?.let { return formatLocation(it) }
        return null
    }

    private fun reverseCurrency(subject: String): String? {
        val wanted = subject.trim().removePrefix("the ").trim()
        if (wanted.length < 3) return null
        val matches = countries.filter { country ->
            country.currencyName.contains(wanted, ignoreCase = true) ||
                (country.currencyCode.isNotEmpty() && country.currencyCode.equals(wanted, ignoreCase = true))
        }.distinct().sortedBy { it.name }
        return when {
            matches.isEmpty() -> null
            matches.size == 1 -> formatCurrency(matches[0])
            else -> {
                val names = matches.map { it.name }
                val listStr = if (names.size <= 3) {
                    joinNatural(names)
                } else {
                    "${joinNatural(names.take(3))} and ${names.size - 3} more"
                }
                "Several countries in my offline data use the $wanted: $listStr."
            }
        }
    }

    // ------------------------------------------------------------- formatting

    private fun formatCurrency(country: Country): String {
        val code = country.currencyCode
        val name = country.currencyName
        return when {
            code.isNotEmpty() && name.isNotEmpty() -> "${country.name} uses the $name ($code)."
            code.isNotEmpty() -> "${country.name} uses $code."
            name.isNotEmpty() -> "${country.name} uses the $name."
            else -> miss("a currency", country.name)
        }
    }

    private fun formatLocation(country: Country): String = when {
        country.continent.isEmpty() -> "${country.name} is in my offline country data."
        country.region.isNotEmpty() -> "${country.name} is in ${country.continent} (${country.region})."
        else -> "${country.name} is in ${country.continent}."
    }

    private fun formatPopulation(n: Long): String = when {
        n >= 1_000_000_000L -> String.format(Locale.US, "about %.1f billion", n / 1_000_000_000.0)
        n >= 1_000_000L -> String.format(Locale.US, "about %.1f million", n / 1_000_000.0)
        n >= 10_000L -> "about " + String.format(Locale.US, "%,d", ((n + 500) / 1000) * 1000)
        else -> String.format(Locale.US, "%,d", n)
    }

    private fun formatSquareKm(km2: Double): String =
        if (km2 == Math.floor(km2)) String.format(Locale.US, "%,.0f", km2)
        else String.format(Locale.US, "%.1f", km2)

    private fun formatSquareMiles(km2: Double): String {
        val mi = km2 * 0.386102
        return if (mi >= 10) String.format(Locale.US, "%,.0f", mi)
        else String.format(Locale.US, "%.1f", mi)
    }

    private fun joinNatural(items: List<String>): String = when (items.size) {
        0 -> ""
        1 -> items[0]
        2 -> "${items[0]} and ${items[1]}"
        else -> items.dropLast(1).joinToString(", ") + " and " + items.last()
    }

    private fun miss(field: String, name: String): String =
        "I don't have $field for $name in my offline country data."

    // ------------------------------------------------------------- lookup

    private fun lookup(raw: String): Country? {
        val key = normalize(raw)
        byName[key]?.let { return it }
        val target = ALIASES[key] ?: return null
        return byName[normalize(target)]
    }

    /** Lowercase, strip accents and punctuation noise, drop a leading "the". */
    private fun normalize(raw: String): String {
        var text = Normalizer.normalize(raw.lowercase(Locale.ROOT), Normalizer.Form.NFD)
            .replace(Regex("\\p{M}"), "")
        text = text.replace('’', '\'').replace("'", "")
        text = text.replace(Regex("[-–—]"), " ")
        text = text.replace(Regex("[.,()\\[\\]]"), " ")
        text = text.replace(Regex("\\s+"), " ").trim()
        return text.removePrefix("the ").trim()
    }

    private fun parseRow(row: String): Country {
        val f = row.split('\t')
        require(f.size == 15) { "Country row must have 15 fields, got ${f.size}" }
        return Country(
            name = f[0],
            iso2 = f[1],
            iso3 = f[2],
            isoNumeric = f[3],
            capitals = f[4].split(";").map { it.trim() }.filter { it.isNotEmpty() },
            population = f[5].toLong(),
            currencyCode = f[6],
            currencyName = f[7],
            continent = f[8],
            region = f[9],
            languages = f[10].split(",").map { it.trim() }.filter { it.isNotEmpty() },
            areaKm2 = f[11].toDouble(),
            dial = f[12],
            independence = f[13],
            dish = f[14]
        )
    }
}
