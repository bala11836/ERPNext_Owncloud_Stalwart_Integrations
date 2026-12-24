package com.example.erp.app

/**
 * P392: walks one sign-in round (chat's or mail's) inside the app, from the service's own address to its return.
 * [back] gets the return link, which is read and never opened, or null: the round failed.
 */
typealias Walk = (address: String, back: (link: String?) -> Unit) -> Unit
